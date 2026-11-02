# Parked: full RAW pipeline for viewing, detection and tracking (2026-10-11)

> **Historical, not a current plan (2026-11-03).** Experimental full RAW viewing has since shipped; thumbnails,
> previews, detection and tracking still use JPEG. The owner is not pursuing the old all-RAW pipeline. See
> [RAW view](../docs/viewer/KEYS.md) and [current status](../docs/STATUS.md).

User, 2026-10-11: "How feasible would it be to completely switch to RAW processing by using the pruned RAW instead of the
JPEG for the viewing and tracking?" ... then "Okay, let's park that for now".

## Facts so far
- Whole-frame decode, one thread (notes/2026-10-11-raw-first.md): camera JPEG to grey 137 ms; crxfast full RAW decode
  90 ms; pruned decode (plane_mask | PRUNE_HF) 48 ms.
- A RAW render needs demosaic, white balance, the camera-to-sRGB matrix (rawcrop reads rgb_cam from the file), a tone
  curve and highlight handling, in C++ (sharplib / imgcore). Estimated (not measured) 30-60 ms on top of the decode.
- Pruned RAW looks soft at 100 % by construction; 100 % viewing would need the full decode (Wiener-denoised at high ISO).
- Thumbnails should stay on the embedded small JPEGs (decoding a RAW per thumbnail is too slow for large folders).
- The detector (YOLO11m-seg fp16, 640 px input) was trained on processed photos: its recall on RAW renders must be
  measured before switching; the tracker's 1/8 grey matching is insensitive to pruning.
- No in-camera lens corrections in a RAW render (wanted by the user; wide angles show raw distortion).

## Plan when resumed
1. C++ RAW render (pruned and full) with timing per frame.
2. Detector and tracker on RAW renders vs JPEG on the tracker bursts (hit rate, recall).
3. Viewer "RAW view": pruned RAW at fit, full or Wiener RAW at 100 %; JPEG only for thumbnails and fallback.
