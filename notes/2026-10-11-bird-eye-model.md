# Bird eye model for the Part Stage (2026-10-11)

Part Stage bird route changed from the classical sharplib eye detector to the `eye-pose-v0` model (branch `bird-eye-model`, `PV` `pt1` to `pt2`).

## Result of the bake-off

Ground truth: human taps by the user on 110 bird frames (round `birdeye1`). The user marked 6 frames "no eye" and left 35 unanswered (the briefed numbers; the exact denominator of each percentage is in the spike's report, not restated here). The score is the share of frames where the predicted eye lies within one eye-box unit of the tap, with `u = max(24, 0.058 x subject long side)` px.

- m320 (eye-pose-v0, ONNX at 320 input, no refinement): 79 % within 1u, 94.5 % within 2u, median error 0.60u, bias about 0.
- m640 (same model at 640): 61 %.
- g320 (m320 plus a tight sharplib refinement window): 66 %.
- Classical sharplib detector (the old route): 0 %.
- m320 minus m640: +0.18 [+0.10, +0.27]; m320 minus g320: +0.13 [+0.03, +0.22] (burst bootstrap 95 % CI).

So the runtime uses the model at 320 input and no sharplib refinement.

## What the runtime does

`field/parts.py` `_bird`: the subject box widened by 1.10, letterboxed (grey 114) into 320 x 320, one ONNX run (onnxruntime CPU, the shared lock and session cache, `FILES['bird']` = `bird_eye_pose_v0_320.onnx`). The eye is the more confident of the two eye keypoints, kept from confidence 0.9 (`BIRD_EYE_CONF`, `pt3`; see the update below). Eye box side `max(24, 0.058 L)`, zone `max(48, 2 x eye box)`; head = box of beak, eyes and head-top keypoints (confidence 0.4 or more, two at least), padded 25 %, at least 0.15 L; with the eye alone a 0.34 L square. The subject mask is not applied to the model input (it halved the classical detector); it only gives the body box. Without the model file `_bird_classic` (the former path) runs; sources are tagged `bird-eye-pose` and `sharplib-eye`.

The `.pt` is the only file the Hugging Face repository ships, so `tools/export_bird_eye.py` exports ONNX with ultralytics in a scratch virtual environment; ONNX output of an export on this machine matched the spike's m320 export to 0.000 px on 12 frames (the files differ in bytes, not in output).

Licences: model card MIT; YOLO11 is AGPL-3.0; trained on CUB-200-2011 (non-commercial image terms); the user exports it themselves; the project is non-commercial (see NOTICE).

## Spike pointers

- Branch `bird-eye-spike`, commit 6bdc2c7: `analysis-scripts/partstage/be_frames.py` (frame picker), `be_run.py` (candidates), `be_report.py`, `be_sheet.py` (contact sheets).
- Scratch artefacts of the spike (not in the repository): the model card and exports under `<scratch>/magpie-bird-eye/model/`, predictions in `preds.csv`, reports in `report.txt`.

## Caveats

- One person's taps on 110 frames of one outing: a CUB-trained model on wild frames; the confidence intervals above are burst bootstraps and not a population claim.
- The behaviour on a bird whose eye is hidden is not measured.

## Update: full round and eye threshold (`pt3`)

The user rated the 35 frames the page had skipped (151 answered: 146 taps, 5 'no eye'). Scores on 146 tapped frames, within 1u
(burst bootstrap 95 % CI of the difference): m320 79.5 % (within 2u 94.5 %, median 0.58u, bias dx +0.00 dy -0.06u), m640 63.0 %,
g320 67.1 %, h320 58.2 %, current classical 2.1 %. m320 - m640 +0.164 [+0.079, +0.250]; m320 - g320 +0.123 [+0.039, +0.205].

'No eye' frames, the user's review of the m320 points: only R52_3215 (conf 1.00) is on the real eye; R52_1338 (0.86) is close;
R52_1529 (0.81) and R52_2019 (0.77) are invented eyes; R52_1528 has no detection. On the 146 tapped frames, 6 eyes have
confidence below 0.9 and 5 of those 6 are misses (more than 1u away). So the bird eye threshold is now 0.9 (`BIRD_EYE_CONF`,
`PV` `pt3`): it drops the invented eyes, the frame falls back to the head box. Small numbers (6 + 5 frames); revisit with more taps.
