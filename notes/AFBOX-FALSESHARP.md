# AF-box mode rated an empty AF box "sharp" (fa4c)

Date: 2026-09-28. Branch `afbox-falsesharp`.

## Report

The user reported that field0925 frames R52_4283 and R52_4284 are marked sharp in the AF-box mode although the area inside the AF box is not sharp, while the Subject mode follows the bird and rates it correctly.

## What happens

Burst R52_4278 to R52_4291 (ISO 5000, RF70-200 with the 2x extender at 400 mm, cpp box backend). From R52_4281 to R52_4287 the camera's AF box stays at the same place (3344,2266 to 3536,2458, 192 px; `box_same`, `frozen` from R52_4283) while the bird moves down and to the right, out of the box. The 100 % crops of the embedded JPEG show empty grey sky inside the box and a sharp bird beside it.

| Frame | lib_tiles_c | fa_tiles | fa_hf | mg_p | YOLO fa_s_cov | fa_s_iou | fa_s_bbn | fa_s_ob25 | fa_s_bf25 | box.yolo before | sub.yolo |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R52_4283 | 0 | 0 | 0.888 | none | 0 | 0.022 | 684 | 0.572 | 1.1 | sharp 0.91 | sharp 0.87 |
| R52_4284 | 0 | 0 | 0.677 | none | 0 | 0 | 753 | 0.50 | 0.9 | sharp 0.92-0.95 | sharp 0.90 |

The Camera and Hybrid sources gave the same result (box.camera 0.84 / 0.85, box.hybrid 0.88 / 0.88, all sharp).

The mechanism:

1. The box holds no crisp edge. The library's contrast model has no p, its band is *no edge*, and there is no merged RAW p (`mg_p`), because the merged model needs the library p.
2. The subject stage (`cppmodel.classify_row`, and `focus_abs.classify` for python/numpy rows) runs whenever the subject has at least 50 boundary points. It computes `p_bird` with the legacy box p, which is NaN here, so `p_bird` uses its "no box p" submodel (`P_COEF` key `('bf', 0, 1)`): p = logistic(5.9488 - 2.3007 * fa_s_ob25 - 2.1542 * fa_s_bf25). For R52_4284 that is logistic(2.86) = 0.946.
3. Without `mg_p`, `p_bird` >= 0.5 decides the band outright. The bird's sharpness became the AF box's band, although the bird mask covers none of the box.

The submodel was meant for a bird inside a box that shows clear sky around it. It had no check that the bird is inside the box at all. Edge steepness, detail contrast and the merged RAW p play no part here (no edge tiles). The noise gate is on, but there is no merged p to gate. Burst normalisation and occluder rejection do not affect the band.

## Fix

`focus_abs.box_off_subject(b, s_cov)`: true when the box band is *no edge* or *no data* and the subject mask covers at most `BOX_OFF_COV` (0.0) of the AF box. Then both `focus_abs.classify` and `cppmodel.classify_row` skip the subject stage and the box keeps its band. A missing cover share (no mask) keeps the old behaviour. The Camera and Hybrid sources use their own cover share through `cppmodel.src_row`. `focus_abs.MODEL_V` goes from `fa4b` to `fa4c`. No `CACHE_V` bump is needed: `rescore` recomputes the bands from the stored features on every folder build. `cppmodel.MODEL_V` is not bumped, because the library features do not change.

The threshold 0.0 means "not a single mask pixel in the box". On field0925, a threshold of 0.25 (the value of `cppmodel.ON_COV`) would add one more frame. The strict value avoids touching a small bird in a large box against clear sky, which is the case the no-box-p submodel was fitted for.

A broader variant (an off-box bird also promoting a measured but failing box) was checked and is not needed: on both data sets every frame with a measured box has a merged p, and with a merged p the subject stage can only veto, not promote.

The Subject mode is unchanged. The AF+Subject mode is unchanged too: it already gives these frames the subject's band (case `nobox`), because it combines the box-only band with the subject band.

## Effect

The measurement: viewer on port 8082 from the worktree, scratch state, before and after the change on the same analysis. The bands come from `/api/folder`.

| Data set | Frames | box.yolo changed | box.camera changed | box.hybrid changed |
|---|---|---|---|---|
| field0925 (unlabelled here) | 3,714 | 271 | 147 | 270 |
| park1, union of the rated frames | 1,411 | 0 | 0 | 1 |

- On field0925, the YOLO AF-box band of 271 frames moved to *no edge*: 23 had been *sharp*, 202 *likely*, 25 *unsure* and 21 *soft*. The frames come from 69 bursts; by ISO band, 42 are below 1600, 222 are in 1600-5000 and 7 are at 6400 or above. All 271 have a YOLO cover share of 0. An offline recomputation of the old and new rules on the same rows gives the same 271 frames. In the four sampled crops (R52_5470, 6092, 6461, 6532) that an agent looked at, the AF box was empty sky and the bird lay outside it. That is an agent's visual check, not a rating.
- The park1 set is the union of the user's anchor rounds (anchor_joined, anchor2_joined, focus_abs_rated: human ratings) and the sharp_audit frames_rated set (agent ratings). On these 1,411 frames the only change is R52_7529 (100EOSR5): box.hybrid moves from *soft* to *no edge*. The user's anchor2 rating for that frame is "no bird"; the agent rating is soft.
- AUC: no labelled frame changes its YOLO or Camera band, so pooled AUC, the AUC in each ISO band and the leave-one-burst-out AUC on these sets are the same before and after. With no changed pairs, the paired burst bootstrap has nothing to resample. The labelled sets cannot see the fix: their frames were chosen with the bird in or near the AF box.
- Not measured: the viewer ratings behind the fa4b refit (249 frames, park1 and field0925) are in the user's local ratings file, which this work did not read. The 271 changed field0925 frames need to be intersected with a copy of those ratings to see whether the refit set contains such frames.

## Files

- `field/focus_abs.py`: `BOX_OFF_COV`, `box_off_subject`, `classify`, `MODEL_V` `fa4c`.
- `field/cppmodel.py`: `classify_row` and its docstrings.
- `docs/viewer/FOCUS-MODEL.md`: the "Bands" list of the bird model and the "Known limitations" item on the AF box.
