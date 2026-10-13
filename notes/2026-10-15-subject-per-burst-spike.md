# Spike: per-burst subject tracking vs per-frame detector tracking (verdict: keep per-frame; drop the subject fallback for registration)

Question (user, 2026-10-15): run the subject detector once per burst and follow the subject cheaply, by default for
everything? Spike by sparrow, branch spike-subj-burst, scripts `analysis-scripts/subj-burst/` (throwaway), outputs
`$MAGPIE_DATA/_scratch/subj-burst/` (analysis.txt, overlays/). Labels HUMAN only (grades G, near-miss N, pair picks P).
Burst-bootstrap 95 % CIs, 2000 draws, paired.

- A = today's AutoSubject: detector seed + combined tracker (detector on every frame, mask per frame).
- B = same seed and seed mask, classic NCC tracker (CPU, no detector per frame), seed mask moved with the tracked box.
- Both rerun with CPU onnxruntime fp32 (exact) for the metrics; parts (eye/head) off.

## Part 0: bursts without a single AF box (the subject-anchor fallback for Burst Registration)

G 4 of 854 frames (0.5 %, all ISO >= 6400), N 0 of 208, P 1 of 377; no burst lacks an AF box entirely. The fallback
would reach almost nothing on these sets: dropped (the test cannot see a benefit; new zone-AF bursts would be needed).

## A vs B

- G sharp vs not (n 817, 49 bursts): A 0.855, B 0.820, B - A -0.035 [-0.084, +0.007].
- G slight-or-better vs soft: A 0.942, B 0.918, -0.023 [-0.050, -0.002].
- N sharp vs not (n 189): +0.015 [-0.040, +0.051].
- ISO >= 6400 (G + N): sharp vs not -0.077 [-0.192, +0.014]; slight+ vs soft -0.090 [-0.256, -0.004].
- P pair accuracy (885 usable picks, 38 items): A 0.647, B 0.619, -0.028 [-0.073, +0.015].
- Agreement: levels 77.5 %; mask IoU median 0.70, B mask lost (IoU < 0.3) on 11.2 % of frames (G 15.7 %).
- The sets can show the difference: the subject shape changes (seed vs frame mask IoU < 0.7) on 63 % of G frames.
- Failure seen (overlay 2): a bird in flight moved, B's NCC box slid onto the grass and read it as sharp.
- Timing (9 bursts, 128 frames, alone on the machine): per frame A 904 ms, B 431 ms on ncnn-vulkan (iGPU); A 1056, B 449
  on CPU onnxruntime. The detector in tracking costs about 3-4 s per burst; the Subject measurement (classify_subject)
  costs about 5-9 s per burst in both and is now the larger share.

## Verdict (magpie)

B fails the kill rule (point loss >= 0.01 on G and P; the G slight-vs-soft CI lies below 0), and it loses most at ISO
>= 6400. Keep the per-frame detector tracker as the default. The speed target for Subject mode is the measurement
(classify_subject), not the tracker. Caveat: the rerun A differs from the cached subj*.jsonl results (backend and
tracker), so these numbers are not comparable with earlier subject studies.
