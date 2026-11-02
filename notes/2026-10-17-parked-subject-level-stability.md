# Parked: Subject level stability under small mask shifts (2026-10-17)

> **Historical, not a current plan (2026-11-03).** Subject scoring now uses the whole Subject ROI, not the sharpest-zone
> selection studied here. These numbers and the proposed fix do not establish stability of the current path; the owner
> is not pursuing this parked effort. See [current status](../docs/STATUS.md).

Status: parked by the lead during the owner's away run; the owner decides whether to pursue it.

## Finding

From `notes/2026-10-17-detector-fast-validation.md` (reference = exact-mode detector, a model, not human labels; 383 frames,
chunk bootstrap 95 % CI):

- A 1-pixel erosion or dilation of the exact `segment_box` mask changes the frame level on 4.2 % [2.2, 6.4] and
  4.7 % [2.6, 7.1] of frames.
- The fast detector (ncnn fp16) changes it on 8.6 % [5.2, 12.2]; fast detect plus an fp32 crop re-segmentation (hybrid) on
  7.3 % [4.3, 10.7], so fp32 re-segmentation does not fix it.
- In the 33 frames fast changed, the masks overlap by 0.977 (median IoU) but the measured sharpest zone box overlaps by
  only 0.40 (median IoU): the zone choice jumps when the mask moves by a few pixels, and the level follows the zone.

## Decision taken without the owner

- Keep `fast` as the default detector mode. The original rule (level change <= 1 %) cannot be met by any detector
  variant while the exact pipeline itself moves 4-5 % under a 1-px mask change. int8, yolo11s and yolo11n are not
  candidates (they lose or change the subject on 6-23 % of frames).

## Plan if pursued

1. eagle: design a zone choice that is stable under mask jitter (for example a soft-weighted or top-k pooled zone score
   instead of an arg-max zone, or a mask eroded by a fixed margin before the zone search), with the 1-px control as the
   stability test (target: level change under a 1-px mask shift well below 2 %).
2. Check that the stable version keeps its agreement with the owner's pair picks (sets C and H) on the same rows.
3. sparrow builds it; MODEL_V of the touched module is bumped.
