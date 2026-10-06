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

(pending)
