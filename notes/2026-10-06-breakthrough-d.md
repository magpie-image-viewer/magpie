# Breakthrough push D: fast combined point tracker (work in progress)

Branch `breakthrough-d`. Research code: `analysis-scripts/track/bt_d_eval.py`, `bt_d_report.py` (throwaway). Bulk
output: `<scratch>/breakthrough/d/`. The truth is the user's own labels (src user + prop_ok); no agent labels.

## Pre-registration (committed before any run)

Protocol as rounds A, B and C (`bt_b_eval`): one click at the first visible user label, never reseeded; 777 visible
and 95 occluded rows, 19 targets, 8 bursts; hit@1, hit@3, median, survival, never-lost, recovery; paired differences
against H3, XF (B), DH (A) and LF[L] (C, the DINO reference); burst bootstrap 2000 draws, 95 % CI, per-burst signs;
LOBO pick on pooled hit@3 (ties hit@1, then median) and the in-sample pick beside it.

Families and grids (fixed in `bt_d_eval.py`):

- XON "Online Steering", 36 configs: prior none x cb {0, 1} x est {med, near} (4), plus prior {h3, ch3} x lam
  {0.15, 0.5} x cb {0, 1} x trust {0, 1} x est {med, near} (32). Fixed constants: cluster radius 1.5 % width, at most
  4 clusters, at least 2 members, score n / (n + 8), accept at 0.15, rho 1.0 % + 0.25 % per frame since the last
  accepted match, chain-box penalty 0.1 per % width, trust at 16 members and 3 times the next cluster, near = the 5
  proposals with the smallest offsets, bank growth as B (radius 1.5 %, cap 400, cluster of at least 4).
- XLF "XFeat Leapfrog", 20 configs: C's LF grid shape, prior none x G {5, 10} x A {1.5, 3} (4), plus prior {h3, ch3}
  x G {5, 10} x lam {0.15, 0.5} x A {1.5, 3} (16); candidates from XON_none_cb0_t0_med; candidate floor 0.15.
- FR "Fine Recentre", 8 configs plus off on every XON and XLF config: patch {32, 48} half px x radius {0.5, 1.0} %
  width x accept {0.5, 0.7}; nested LOBO (base config, then FR).
- Chain-free subfamilies XON-nc (prior none / h3, cb 0: 20 configs) and XLF-nc (prior none / h3: 12 configs).

Speed variants (each re-runs the XON and XLF grids on a new keypoint cache, compared paired with the same config on
B's cache): XFeat input 1/8 (`s8`), top-k 2048 (`k2048`) and 1024 (`k1024`) on the 1/4 grey; ONNX backbone (`onnx`,
outputs checked against torch first); matching every 2nd frame with H3 between (`skip2`, runtime option).

Correction: XON-nc has 10 configs, not 20 (prior none x est (2), plus prior h3 x lam x trust x est with cb 0 (8));
the code was right, the count above was a slip.

### Second pre-registration (after the first results of XON, XLF and FR were seen; committed before its run)

- XRO "ROI Keypoints", 16 configs: XON with the keypoints of every frame from XFeat (ONNX export, checked against
  torch) on a square crop around the H3 prediction (the click on the seed frame). Base config {XON_none_cb0_t0_near
  (chain-free in-sample pick), XON_ch3_l0.15_cb1_t1_med (in-sample pick)} x crop half side {5, 10} % width x crop
  grey {1/2, 1/4} x union with the global 1/4 keypoints {no, yes}. At most 1024 crop keypoints; crop side a multiple
  of 32. Its own LOBO family (XRO, chain-free XRO-nc); it is post hoc relative to the XON results (the base configs
  were picked on all bursts), so its in-sample number is optimistic and only its LOBO number goes beside the others.
- Speed variants now run as: `onnx`, `s8` (ONNX on the 1/8 grey = 2 x 2 box mean of the 1/4 grey), `k2048`,
  `k1024` (ONNX, 1/4 grey) and `skip2` (B's cache); XON and XLF grids, no FR.

### Third pre-registration (speed variant, after the decode benchmark; committed before its run)

- `prvw`: XFeat (ONNX, top-k 4096) on the grey of the CR3's embedded preview JPEG (PRVW uuid box, 1620 x 1080),
  keypoints scaled to full pixels per axis; XON and XLF grids, no FR, paired against the same config on B's cache.
  Reason: decoding the preview takes about 5 ms against about 90 ms for the 1/4 grey of the full JPEG. The rest of the
  pipeline (pan, KLT, H3, NCC) keeps the 1/4 grey in this test.

## Results

All numbers are on the user's own labels (src user + prop_ok), 777 visible rows, 19 targets, 8 bursts; hit@1 / hit@3
in % of rows within 1 % / 3 % of the image width; [ ] = burst bootstrap 95 % CI (2000 draws); signs = bursts better /
worse / equal. [L] = leave-one-burst-out pick, [i] = in-sample pick (optimistic). Full tables:
`<scratch>/breakthrough/d/report_d.txt` (B's torch keypoints), `report_d_prvw.txt` (preview keypoints),
`speed_acc.txt` (paired speed variants).

### Families on B's keypoints (torch XFeat, 1/4 grey, top-k 4096)

| family | hit@1 | hit@3 [CI] | median % | d hit@3 vs XF [CI] signs | d hit@3 vs LF[L] [CI] signs |
|---|---|---|---|---|---|
| H3 | 40.3 | 56.8 [35.7, 75.7] | 1.46 | | |
| XF (B) | 56.6 | 74.1 [60.7, 88.2] | 0.77 | | |
| DH (A) | 39.8 | 75.0 [61.2, 88.0] | 1.40 | | |
| XON[L] (36) | 54.4 | 69.2 [53.2, 83.5] | 0.82 | -4.9 [-26.0, +12.2] 2+/5-/1= | |
| XON[i] | 67.3 | 81.1 [67.3, 93.3] | 0.60 | +6.9 [-11.9, +22.0] 5+/2-/1= | |
| XLF[L] (20) | 57.5 | 77.3 [68.7, 88.0] | 0.74 | +3.2 [-9.7, +16.3] 3+/2-/3= | -14.2 [-23.4, -5.3] |
| XRO[L] (16, post hoc grid) | 61.6 | 78.2 [69.3, 89.3] | 0.65 | +4.1 [-9.5, +19.4] 5+/2-/1= | -13.3 [-20.8, -5.3] 0+/6-/2= |
| XRO[i] | 69.6 | 86.0 [78.5, 94.2] | 0.52 | +11.8 [+3.1, +23.1] 6+/1-/1= | -5.5 [-13.0, +1.1] |
| LF[L] (C, DINO) | 62.7 | 91.5 [87.1, 96.3] | 0.70 | +17.4 [+6.2, +30.6] 6+/1-/1= | |

Fine Recentre does not raise hit@3 under nested LOBO on any family and lowers hit@1 at radius 1 % (XON+FR[L] hit@1
48.4 against 54.4).

### Speed variants (paired, family LOBO on the variant's cache against the family LOBO on B's cache)

| cache | XON[L] hit@3 | d [CI] signs | XLF[L] hit@3 | d [CI] signs |
|---|---|---|---|---|
| B torch 1/4 (base) | 69.2 | | 77.3 | |
| onnx 1/4 | 69.1 | -0.1 [-0.4, +0.0] 0+/1-/7= | 79.3 | +1.9 [+0.0, +4.3] 4+/1-/3= |
| prvw (preview 1620 x 1080) | 73.5 | +4.2 [-1.9, +14.6] 4+/2-/2= | **85.1** | +7.7 [+1.3, +15.9] 5+/0-/3= |
| s8 (1/8) | 79.4 | +10.2 [+1.0, +21.5] 5+/2-/1= | 75.3 | -2.1 [-10.0, +6.5] 3+/4-/1= |
| k2048 | 65.8 | -3.5 [-13.0, +5.2] | 78.1 | +0.8 [-4.2, +4.3] |
| k1024 | 61.9 | -7.3 [-23.9, +6.9] | 72.1 | -5.3 [-15.3, +2.4] |
| skip2 (match every 2nd frame) | 66.4 | -2.8 [-9.4, +2.3] | 74.6 | -2.7 [-6.3, -0.2] 1+/5-/2= |

Paired per config (same config, variant against base) the picture is the same: onnx is equal within 0.6 points on
four of five configs (XLF_h3_G10_l0.5_A3 -5.7 [-14.5, +0.0], one burst, a cascade from tiny keypoint differences);
skip2 loses 3.5 to 7.1 points of hit@3 on every config; s8 loses 8.5 to 10.7 on the two best XON configs while its
XON LOBO gains (the s8 grid ranks other configs first; read the s8 LOBO gain as noise between configs, not as a
benefit of 1/8).

**prvw XLF** on its own report (`report_d_prvw.txt`): XLF[L] 63.8 / 85.1 [78.3, 93.2] / 0.66; vs XF +10.9 [+0.3,
+25.2] 4+/1-/3=; vs LF[L] (DINO) -6.4 [-12.4, -1.3] 1+/6-/1=, hit@1 vs LF +1.2 [-13.1, +15.5]; chain-free XLF-nc[L]
84.3 [77.8, 92.8]. Per burst hit@3 (crow-ground, crow-sky, reeds, sky-birds, soccer, tern, tit, wagtail): 86.8,
97.4, 69.5, 91.2, 80.4, 100, 100, 77.8 (LF[L]: 92.3, 100, 89.4, 94.1, 81.1, 98.5, 100, 90.1). Caveat: prvw is one of
six caches tried; choosing the cache by its result is a selection over six, which the LOBO inside each cache does not
cover. The likely cause (unverified): the camera's preview is low-pass filtered when it is scaled, so XFeat sees
cleaner, more repeatable texture at a scale near its training images.

XRO paired against its base XON config (`speed_acc.txt`): union with the global keypoints (u1) helps the in-sample
ch3 config (+4.9 [-2.3, +18.3] at h10 s2), ROI keypoints alone (u0) lose 1.5 to 11.5 points. The cheapest variant
without any global XFeat (XRO_ch3_l0.15_cb1_t1_med_h5_s4_u0) has hit@3 76.7 against 81.1 for its base, d -4.4
[-24.3, +15.0].

### Strips (green user, blue H3, red XF, orange XRO_ch3_l0.15_cb1_t1_med_h10_s2_u1)

`<scratch>/breakthrough/d/strips/`: sky-birds t2 orange stays on the bird (head or tail end) while blue drifts off
the bird; crow-ground t1 orange slides from the eye to the cheek and beak (and has no marker on f36 to f42); wagtail
t2 orange holds the eye to f32, then sits on the throat and chest (off by about one head size) while red jumps to the
wing; soccer t2 orange follows blue to the lower back of the head, below the label, after the head turns.

### Cold timing (one burst, tit-leaves-0924, 62 frames, one target)

`bt_d_pipe.py cold`, `time.perf_counter` per stage, decode with 4 threads, XFeat threads as given, under `taskset` on
12 cores, load average 0.3 to 2.9 (no other job of this agent running). ms per frame; track and ROI per tracked frame.
Every row whose cache exists was checked against the eval run on cached inputs: max difference 0 px (dec1: 9.2e-6
px).

| run | decode | pan | KLT | XFeat | track | sum | 60 frames | accuracy delta (hit@3, paired, family LOBO) |
|---|---|---|---|---|---|---|---|---|
| A torch 1/4, 2 threads, XON | 40.0 | 8.3 | 26.7 | 303.7 | 21.1 | 399.8 | 24.0 s | base |
| B torch 1/4, 4 threads | 41.0 | 9.1 | 27.5 | 252.3 | 27.0 | 356.9 | 21.4 s | 0 (same keypoints) |
| C onnx 1/4, 4 threads | 42.0 | 9.0 | 27.1 | 174.3 | 32.9 | 285.3 | 17.1 s | XON -0.1, XLF +1.9 |
| D onnx 1/8 | 42.2 | 9.4 | 27.3 | 40.3 | 44.3 | 163.5 | 9.8 s | XON +10.2, XLF -2.1 (config -10.7) |
| E onnx 1/4, top-k 2048 | 43.2 | 9.7 | 28.2 | 184.6 | 16.6 | 282.1 | 16.9 s | XON -3.5, XLF +0.8 |
| F onnx preview, XON | 44.7 + 1.1 | 10.2 | 27.9 | 101.1 | 44.6 | 229.6 | 13.8 s | XON +4.2 |
| G onnx preview, XLF (best) | 45.5 + 1.1 | 9.9 | 27.7 | 100.1 | 95.5 | 279.9 | 16.8 s | XLF +7.7 |
| H XRO h10 s2 u1 | 46.0 | 10.0 | 27.8 | 187.0 + ROI 32.7 | 60.7 | 364.2 | 21.9 s | +4.9 (config) |
| I XRO h5 s4 u0 (no global XFeat) | 43.4 | 9.8 | 27.6 | ROI 2.6 | 12.0 | 95.5 | 5.7 s | -4.4 (config) |
| J = G with one decode (dec1) | 30.5 + 1.1 | 9.9 | 27.8 | 100.6 | 98.2 | 268.1 | 16.1 s | unverified (one target: 9e-6 px) |

Model load (once): torch 1835 ms, ONNX 40 to 55 ms. Decode microbenchmark (one thread, crow-ground, `dectime`): 1/4
grey 90.9 ms, 1/2 grey 94.8, 1/2 grey of a 10 % crop 81.9 (entropy decoding dominates; a region barely helps), 1/2
plus 2 x 2 mean 106.3 (replaces two decodes), preview grey 5.2 ms.

cProfile of G (`profile_tit-leaves-0924_Gprof.txt`, internal time over 17.9 s): ONNX run 4.93 s, JPEG decode 2.33 s
(4 threads), KLT 1.72 s (already sharplib), XFeat candidate matching (`Bank.candidates`) 1.52 s own / 2.63 s with
callees (43 ms per frame: a 400 x 4096 x 64 product, float16 to float32 conversion and two argmax passes), H3 NCC
FFTs (`point_eval._maps`, cumsum, rfft2) about 3 s, pan 0.61 s, XFeat post-processing (resize, bicubic, nonzero) about
0.95 s.

### Top time sinks of the best recipe (G, 280 ms per frame) and fixes

1. Global XFeat, 100 ms (preview) / 174 ms (1/4 ONNX) / 304 ms (torch). Done: ONNX (-43 %) and the preview input
   (-43 % more, accuracy up). Next: run XFeat in its own thread overlapped with decode and KLT (the stages are
   independent until tracking); fp16 or int8 ONNX (untested); ROI keypoints in place of the global pass (I: 2.6 ms,
   but -4.4 points).
2. Tracking in Python, 95 ms (XLF: XON source pass, candidate refine, steering). The runner port to sharplib covers
   H3, NCC, steering and bridge. Outside it: `Bank.candidates`, 43 ms. Fix: keep descriptors float32 (no per-frame
   conversion) and match only keypoints within a gate around the H3 prediction (a few hundred of 4096), or move the
   mutual nearest-neighbour step into sharplib next to the runner.
3. Decode, 45 ms wall (4 threads; two decodes of the 8192 x 5464 JPEG per frame). Fix: one 1/2 decode plus a 2 x 2
   mean (J: 30.5 ms, -33 %, accuracy unverified beyond one target), or, further, the whole pipeline on the preview
   (5 ms per frame on one thread; pan, KLT and H3 at 1/5 scale are untested).

### Recipe for the runner (best fast so far: XLF on preview keypoints)

- Per frame: decode the preview JPEG from the PRVW uuid box (`PRVW` box size at 4 bytes before the tag; the JPEG starts
  at the first FF D8 after it), grey, XFeat ONNX (`xfeat.onnx`, input the grey resized down to a multiple of 32, top-k
  4096, heatmap NMS 5 x 5 above 0.05, bicubic descriptor sampling, L2 norm), keypoints scaled to full px per axis
  (8192 / 1620, 5464 / 1080).
- Seed bank and candidates exactly as `Bank` in `bt_d_eval.py` (XON_none_cb0_t0_med): mutual nearest neighbours with cosine
  similarity at least 0.82, proposals = keypoint + bank offset, clusters of radius 1.5 % width, at most 4, at least 2
  members. Candidate format unchanged from B's `res_xfeat.pkl` per-frame lists: `(point full px, members n, score n /
  (n + 8))`.
- Steering: C's Leapfrog Steering on those candidates, config XLF_ch3_G5_l0.5_A3 (in-sample on prvw) or the LOBO picks
  in `report_d_prvw.txt` (mostly XLF_ch3_G5/G10_l0.5_A3); the chain-free XLF_h3 variants are within 1 point.
- No Fine Recentre stage.

### sharplib code that could replace hotspots (report only)

- `sharp_track_match` / `sharp_track_peaks` (NCC template search with scales and k peaks): the Python NCC of H3, the
  candidate refine and Fine Recentre.
- `sharp_jpeg_decode` (region and scale): already the decoder; the preview JPEG goes through the same call.
- `sharp_mh` (`motion.h`, NCC blocks): pan.
- `sharp_klt_*`: already used.
- No sharplib export does descriptor matching; a mutual nearest-neighbour kernel would be new.

### Not verified

- dec1 accuracy over all bursts; the whole pipeline on the preview grey; fp16 / int8 ONNX; XRO with preview global
  keypoints (the next combination); timings on other bursts and under load (the cold series ran on one burst at
  load below 3; earlier runs under load 5 to 7 were 1.5 to 2 times slower).
