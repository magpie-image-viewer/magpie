# Small neural network for blur estimation: design (eagle, 2026-10-14)

> **Historical design, not a current plan (2026-11-03).** The owner is not pursuing the parked NN sharpness scorer.
> Later NN work and the removal of ResFiLM postdate this design; the 854-frame graded set is retired. See
> [current status](../docs/STATUS.md).

Status: design only. No training run, no runtime change. Prototypes (timing and one generator check) in
`notes/eagle/proto/2026-10-14-nn-*.py` and `notes/eagle/proto/2026-10-14-quincunx-blur.py`.

Label sources: every evaluation label below is **human** (the user's Pair Rating picks, the 854-set grades, the
near-miss grades). Training labels are synthetic (known blur put on real RAW tiles). No agent label is used anywhere.
The source frames for training are chosen by an automatic reading (merged11), which is a selection rule, not a label.

## 1. Recommendation

- Try first: a per-tile blur regressor (architecture A below), about 85k parameters, input the two green Bayer
  planes (G1 and G2 shifted onto G1) noise-normalised, output per 8 x 8 plane-px cell: log2 of the added blur D,
  its log sd, and a motion logit. Trained on synthetic blur put on real, sharp, low-ISO RAW tiles. The frame score is
  the inverse-variance mean of log2 D over the pair crop (or the AF box).
- The Siamese ranker (architecture B) comes second, and only as a fine-tune of the same tower on the human picks, if
  A passes the go rule.
- The hard baseline is S1 (in-band fine-detail energy, noise-normalised, on the pair crop): within-burst pair accuracy
  0.854 against merged11 0.761 on the 5p protocol (371 frames, 39 bursts). The network has to match S1 alone or add
  to merged11 + S1. It is not enough to beat merged11.
- Tooling: PyTorch is already on this machine (CPU build 2.14.0, Python 3.14.7) in the launch.py export environment
  `.venv-yolo-export` (it is there for the YOLO export). Train with it, research only; export ONNX; run with
  onnxruntime, which the viewer already loads for the detector. No new runtime dependency.
- Cost: 16 ms per pair crop (240 x 240 plane px) on one thread with onnxruntime, about 2 min for a 7000-frame shoot on
  one thread (measured with random weights, section 6). Training: about 750 tiles per second, 8 threads.

## 2. Problem statement

Quantity: the blur of the subject part of a frame on the pair scale, the effective disc diameter D in sensor px, or at
least its rank inside a burst. The pair scale is relative to the burst's base crop: u = log2 hypot(D, D0) with D0
not identified by the anchors (5n). So a network trained on blur added to real frames estimates the same relative
quantity, which is the right one for the pair task.

Observation model (one green Bayer plane pair, DN above black):

    G(x) = [S * h_sys * h_extra](x) sampled on the green quincunx + n(x),  var n = a m + b  (per frame)

- S: the scene (feather, fur, grass, eye, highlights).
- h_sys: OLPF (4-spot, about 1 sensor px), pixel aperture (box, sigma 0.29 px), diffraction (f-number), lens MTF. It
  is the same in every frame of a burst (same lens, same N).
- h_extra: what the network estimates: defocus (near a disc on long lenses), motion (a line segment), or both.
- n: Poisson-Gaussian noise, (a, b) known per frame (Frame Noise a, Dark Strip b). Not modelled by (a, b): row-pair
  and column pattern noise (R5 Mark II, shared by G1 and G2, section 5g), and the C-RAW quantisation (L0 hard
  threshold at about one noise sd at low ISO, inferred, 5g).

Known per frame: (a, b), ISO, N, focal length, black and white levels, CFA phase, the pair crop and the AF box. Not
known: S, h_sys exactly, D0, motion direction.

What a network can add over S1. S1 is an energy: it rises with scene contrast and with the amount of fine detail in
the crop, not only with sharpness. Inside a burst, contrast and detail change with pose, head turn, exposure and
occlusion. A blur estimator that reads the shape of the fine-detail falloff (for example the ratio of the 0.15 and
0.25 cycles per sensor px bands, edge profile shapes, the alias residue G1 - G2s) is contrast-invariant in principle.
Hand-built content-invariant readings (band ratio v1, Registered Spectral Ratio, edge widths) have each lost to energy
readings on within-burst pairs (5k: RSR 0.813 vs merged11 0.944 on near-miss pairs; 5p: A2, A3, A4 0.676-0.722 vs S1
0.854). The bet is that a network learns a content-invariant estimate with lower variance than these hand-built ones.
This is a bet, not a derivation.

## 3. Training data

### 3.1 Clean sources

- Pool: field bursts outside the evaluation sets (outside the 46 Pair Rating items and outside the bursts of the
  854 set and of the near-miss set). Shoots park1, park30sep, cam0929. Count the pool in step 0 of the experiment
  (estimate: a few hundred bursts of the 581 field bursts).
- Per burst, take the frame with the highest merged11 p and, from it, the subject part crop (eye or head part where
  the Part Stage finds it, else the AF box), 512 sensor px. Selection by an automatic reading: some sources will be
  soft. A soft source only shifts the label of all its training samples by the same D0, so it adds label noise in
  absolute D but not in rank. Drop sources with merged11 p < 0.8.
- ISO <= 1600 for the main pool (low own noise; the generator adds noise up to the target). A second pool at
  ISO 1600-5000 for content variety, with its own noise handled by the top-up (3.3).
- Why real sources and not synthetic scenes: real feather and fur texture is off every parametric texture model
  (5k: real feather L1/L2 outside the dead-leaves family). The network must learn on the content it will see.
- A small synthetic share (10 %): dead-leaves and slanted edges rendered through an explicit h_sys (4-spot OLPF, pixel
  box, diffraction at N 5.6-14). This share has an absolute D0 and lets us check that the network's absolute scale is
  sane. It is not needed for ranking.
- Do not use the Pair Rating base frames as sources in the first experiment. They are in the evaluation bursts, and
  leave-one-burst-out would need one training run per burst. Section 5.3 gives the optional K-fold variant.

### 3.2 Degradations (h_extra)

- Defocus, 60 %: disc of diameter D, D = 0 with probability 0.15, else log-uniform 0.7-12 sensor px. Rim variants
  (lens aberrations): uniform; radial weight 1 + q (r / R)^2 with q uniform in [-0.3, +0.3] (spherical aberration
  makes the rim brighter on one side of focus and darker on the other); rim softened by a Gaussian of 0.1 D.
- Motion, 20 %: line segment length L log-uniform 1-15 px, angle uniform, profile uniform or triangular.
- Both, 20 %: disc then line.
- No extra diffraction, OLPF or pixel box: the real sources already carry h_sys of their own lens and N, and a burst
  does not change N. Adding them again would double them. Diffraction by f-number enters only through the synthetic
  share (3.1) and through the gap checks (5.4).
- Label: log2 hypot(D, 0.5) for defocus (the 0.5 px floor keeps log2 finite and matches the pair-scale convention
  hypot(D, D0) with a small D0), and a motion label 1 when L > 2 px. The motion length is a third output, optional.

### 3.3 Blur on the green quincunx, not plane by plane

The synthetic blur must be applied on the green quincunx lattice: G1 and G2 placed in a full-resolution array (zeros at
R and B sites), FFT, multiply by the OTF at the true frequencies inside the diamond |fx| + |fy| < 0.5 cycles per sensor
px and by 0 outside it, inverse FFT, read the green sites, times 2.

Blurring each Bayer plane alone (what `field/pairs.py anchor_plane` does) applies the OTF at the aliased plane
frequency, not at the true one. Content beyond the plane Nyquist limit on one axis (the content behind the Alias Meter
D, 5p) then survives the blur far too strongly. Checked numerically (`notes/eagle/proto/2026-10-14-quincunx-blur.py`,
noise-free cosine at 0.30 / 0.05 cycles per sensor px, Gaussian PSF):

- sigma 0.5 px: hf amplitude truth 0.634, per plane 0.812, quincunx 0.632.
- sigma 1.0 px: truth 0.161, per plane 0.434, quincunx 0.161.
- sigma 1.5 px (about a 6 px disc): truth 0.016, per plane 0.154 (9x), quincunx 0.017.
- Relative rms error of the whole green field: per plane 0.19-0.43, quincunx 0.02-0.07 (FFT edge leakage only).

A network trained on per-plane blur would learn that alias content (G1 - G2s) persists at large D, and that is false on
real frames. Side effect for the Pair Rating (not part of this design): the anchors keep too much beyond-Nyquist
content, so they may look a little sharper than their nominal D. The size of that effect on the pair scale is not
measured (5p: one-axis alias power is about 0.12 of the in-band hp power at D 0 in the synthetic model).

### 3.4 Noise

- Target noise (a_t, b_t): drawn from the empirical distribution of measured frames (Frame Noise a, Dark Strip b of
  the field frames, per body), not from a body table. Stratify so that each ISO band (< 1600, 1600-5000, >= 6400) gets a
  third of the samples.
- Exposure: scale the source by k, log-uniform 0.3-2 (dark and bright crops). The source noise becomes k^2 (a_s m +
  b_s).
- Top-up: the blurred source keeps its noise filtered by H (spectrum sigma^2 |H|^2). Add white noise shaped by
  sqrt(max(1 - |H|^2, 0)) and scaled by sqrt(local k^2 (a_s m + b_s)), as `pairs.anchor_plane` does, then white noise of
  variance (a_t m + b_t) - k^2 (a_s m + b_s) (Poisson part from the local signal level). Check that the result's
  quincunx residual reads (a_t, b_t) within 5 % (Frame Noise estimator, section 4).
- Pattern noise: add R5 Mark II row-pair pattern (Dark Strip row-pair correlation 0.41-0.56, b_row from the strip of the
  target frame) to 30 % of the samples. G1 and G2 share it, so a network that learned G1 x G2 coherence as "signal"
  would read row banding as detail without this.
- C-RAW: park1 and park30sep are C-RAW. Emulate the L0 threshold on 50 % of the samples: LeGall 5/3 transform of
  each plane, L0 high bands with a dead zone at the measured comb step (HL 40, HH 80 DN at ISO 2000-12800; 36 / 72 at ISO
  400, 5g), inverse. The source already went through it once; the emulation applies it to the new blur and noise.
  Inferred model of an unpublished codec: the gap check in 5.4 has to confirm it.

### 3.5 Input domain and normalisation

- RAW, not rendered. Every RAW reading beat the JPEG and the rendered-domain readings on this project's high-ISO
  frames, the noise model is exact only in RAW, and the camera JPEG adds noise reduction and sharpening that depend on
  ISO (section 7a).
- Two channels: G1 and G2s (G2 moved onto the G1 positions by the band-limited half-px shift of 5p), each as
  (P - local mean over 7 x 7) / sqrt(a m + b). Units: noise sd. Keep the two channels separate: the network can then
  learn the noise-unbiased G1 x G2 product (green-pair rule, section 0) and the alias residue G1 - G2s.
- R and B planes are left out in the first experiment (more noise, lateral CA, 5g showed no gain from four-plane edge
  readings).
- Contrast augmentation: scale the detail about the local mean by c, log-uniform 0.3-1.5, before the noise. The
  estimate must not follow contrast.
- Tile size: 64 x 64 plane px for training (128 sensor px), cut from a 96 x 96 generated window so that the blur has no
  wrap-around edge.

## 4. Architectures

### A. Per-tile blur regressor (try first)

    input  2 x H x W (noise sd units)
    conv3x3  2->16, s1, ReLU
    conv3x3 16->24, s1, ReLU          full resolution: the 0.15-0.25 cycles per plane px band lives here
    conv3x3 24->32, s2, ReLU
    conv3x3 32->32, s1, ReLU
    conv3x3 32->48, s2, ReLU
    conv3x3 48->48, s1, ReLU
    conv3x3 48->64, s2, ReLU          receptive field 31 plane px = 62 sensor px (covers a 12 px disc and a 15 px streak)
    conv1x1 64->32, ReLU
    conv1x1 32->3                     per 8 x 8 plane-px cell: mu = log2 D, s = log sd, m = motion logit

84,523 parameters (counted by the prototype).

- Loss: Gaussian NLL of the label under N(mu, exp(s)^2) per cell, plus a binary cross-entropy for motion, plus a
  within-source ranking term: two samples from the same source tile with different D must order correctly (logistic
  loss on mu_1 - mu_2). The NLL lets the network say "no information here" (flat sky, saturated highlights, pure noise)
  with a large sd instead of a wrong mu. This replaces the content gates of the hand-built readings.
- Frame score: the inverse-variance mean of mu over the cells of the region, sum(mu / sd^2) / sum(1 / sd^2), with its
  se. Report also the 25th percentile of mu (the sharpest quarter), which follows the user's habit of judging the
  sharpest part (open question in section 6 of KNOWLEDGE).
- Fully convolutional: the same weights run on any crop size, and the cell map is a blur map for the RAW view.

Predicted wins:
- Bursts where exposure, contrast or pose changes across frames (S1 follows contrast).
- Thin features on flat background (a line or eye ring on sky): the sd weighting uses the few informative cells and
  ignores the flat ones, where an area energy is diluted.
- Motion against defocus: S1 and the pair scale cannot separate them (5m: motion frames read 5.1 and 6.7 px).

Predicted losses:
- The sharp end, D < 2 px, where the OLPF and pixel aperture dominate h_sys and the added blur changes the spectrum
  little (5p: A2 changes 18 % from D 0 to 1 px; 5k: the 1.5 px step is not resolvable from one patch pair). An energy
  reading uses all bins with full SNR; a shape reading needs a reference that the network must infer.
- ISO >= 6400 on dark crops: little shape information left.
- Any content type absent from the source pool (cats and horses are rare in the field set).
- Synthetic-to-real gap: real defocus PSFs of long telephoto lenses (cat's eye off axis, onion rings), real motion
  (curved, rotation of the head), C-RAW.

### B. Siamese ranker (second)

    score(x) = tower_A(x) pooled to a scalar (the same frame score as A)
    P(A sharper than B) = sigmoid(c (score_B - score_A))  (Davidson ties as in pairs.py fit_bt)

- Same tower, so B costs nothing extra at runtime and keeps a per-frame output.
- A true pair network (both crops in one input, cross-attention or a correlation layer on registered crops) can read
  relative blur directly, like the Registered Spectral Ratio. It needs registration and gives no per-frame number, and
  RSR lost to merged11 by -0.131 on the near-miss pairs (5k). Not proposed.
- Fine-tune on human picks: 2810 picks, 46 items (about 39 usable bursts). That is too little to train 85k weights. Fine
  -tune only the head (1x1 layers, 2,179 weights) and keep the tower frozen, inside the leave-one-burst-out loop, with
  Davidson-BT loss on frame-frame and frame-anchor picks. The anchors enter as images blurred by the quincunx
  generator (3.3), not the served per-plane anchors.
- Risk: overfitting to the 39 bursts' content and to the user's crop choice; the head-only fine-tune and LOBO bound it.

Why A first: A uses only synthetic labels, so the full human set stays a clean test; it gives a px number and a map; B is
A plus a fine-tune and is only worth doing if A's ranking is already close to S1.

## 5. Evaluation protocol

### 5.1 Sets (all **human**)

- P: Pair Rating fit set, frames_u.csv `in_fits` = 1 without item 2: 371 frames, 39 bursts (as in 5p). Items 1, 23,
  26 excluded; items 3, 21, 29 have no px scale. ISO bands: < 1600 64, 1600-5000 174, >= 6400 133 frames. Sensitivity
  run with item 2 (377 frames, 40 bursts).
- G: the 854 set (839 usable rows, sharp 515 / soft 324), AF box region, for the frame AUC.
- N: near-miss set, 13 bursts, 200 frames, within-burst binary pair accuracy (5g protocol).

### 5.2 Metrics and baselines

- On P, region = the pair crop as pairs.py cut it (480 sensor px, shifted by the frame's registration). Metrics as in
  5p: pacc (within-burst pairs with |du| > 0.28 log2), pacc_s (both frames below 3 px), auc12 (one frame below 2 px,
  the other 2-3 px), rho_wb. Baselines on the same pairs: merged11 0.761, S1 crop 0.854 (5p). The brief's merged11
  numbers (AUC 0.827, pacc 0.769) are the 5n protocol (target P(D < L1), 1257 pairs); report both protocols.
- On G and N, region = the AF box. Baselines: merged11 binary and pooled AUC (5g), RAW Detail 0.830 on N.
- Paired differences against S1 and merged11, burst-bootstrap 95 % CI (500 draws, resample bursts).
- Combination: LOBO logistic regression, y = [D < 3 px] on P, merged11 + S1 with and without the network score.
- Per ISO band and per D band, as in 5p.

### 5.3 Leakage control

- Training sources come from bursts outside P, G and N. One training run serves all three tests, and LOBO is needed only
  for the combination fits and for B's head fine-tune.
- Optional K-fold variant (to use the pair-set base frames as sources): 5 folds by burst, sources from the 4 training
  folds plus the outside pool, 5 training runs.

### 5.4 Synthetic-to-real gap checks (before the human test)

1. Held-out synthetic: per D band, bias and sd of log2 D on held-out sources (different bursts) at each ISO band.
   Expected: sd < 0.3 log2 for D >= 3 at ISO < 6400.
2. Known blur on real frames: the quincunx generator applied to the base crops of P (the network never saw them), D 1.5,
   3, 6 px. The network must read the added blur monotone in every burst, and log2 hypot(D, D0) within 0.3 log2 for
   D >= 3 px.
3. Alias residue: the generated tiles' A1 by D band must match the real P medians (5p: 0.255 below 1.5 px, 0.211, 0.194,
   0.098, 0.034 at 4.5 px and above). This tests the quincunx blur and the C-RAW emulation together.
4. Noise: the generated tiles' quincunx a must read the target a within 5 %.
5. Static null for motion: the motion head on frames the user graded sharp (P and N): false motion rate. On the 6
   motion-marked frames of frames_u.csv the head is reported, not scored (too few).
6. When shot: Set 1 slide stack (known defocus by slide position, ISO ladder): read D against the thin-lens D, per ISO;
   Set 6 aperture ladder: the network's D0 change with N against the Airy prediction (it must not treat diffraction
   as defocus differently from the sources it learned from).

### 5.5 Go and kill rules

- Gate before the human test: check 2 fails (non-monotone in more than 3 of 39 bursts, or bias > 0.3 log2 at D >= 3)
  means a generator gap. Fix the generator once; if it fails again, stop.
- Go (continue to B and to a runtime spike): on P, network pacc >= 0.854 (S1) with the paired difference CI lower bound
  above -0.03, or the network added to merged11 + S1 gives pacc +0.02 with the CI lower bound above 0. And on G, AUC not
  below merged11's by more than 0.01 in any ISO band (no regression at high ISO).
- Kill: network pacc on P below 0.80, or the paired difference against S1 has a CI upper bound below 0, and the
  combination adds less than +0.01 with a CI that includes 0. Kill also if the network beats S1 only in bursts where S1
  and the network both beat merged11 by less than the CI (no new information).
- Partial: if the motion head reaches a static null false rate <= 5 % with useful recall on the user's motion grades,
  keep it as a motion flag even if the blur output is killed.
- Control: a linear model on the same synthetic data (log energies of 8 radial bands of G1 x G2s and of G1 - G2s,
  noise-subtracted, about 20 weights) trained with the same loss. If the network does not beat this control by +0.02
  pacc on P, the depth is not earning its keep; ship the linear model instead if it beats S1.

## 6. Tooling

### 6.1 Machine (read-only checks, 2026-10-14)

- CPU: AMD Ryzen AI 7 PRO 350 (Zen 5, 8 cores, 16 threads), AVX-512 incl. VNNI and BF16. RAM 30 GB.
- GPU: integrated Radeon 860M (Krackan). No nvidia-smi, no rocm-smi: no CUDA, no ROCm installed. Training is CPU only.
- The viewer venv's numpy links a reference CBLAS: sgemm 8.8 GFLOP/s on 1024 x 1024 (measured). numpy is the wrong
  engine for training or inference of a network here.

### 6.2 Training: PyTorch

- Already installed: `.venv-yolo-export` (created by launch.py for the YOLO export) has torch 2.14.0+cpu on Python
  3.14.7, mkldnn available. Licence: BSD-3-Clause (PyTorch), compatible with the project's GPL-3.0-or-later;
  onnxruntime is MIT. It is research-only use from `analysis-scripts/`. The
  runtime never imports it (tools/check_imports.py stays OK).
- Decision for the user: either use that existing environment as is (no install), or make a separate research venv
  with the CPU wheel (`pip install torch --index-url https://download.pytorch.org/whl/cpu`, about 200 MB wheel, plus
  onnx for export) so that training never depends on the detector export environment. Recommended: the separate venv
  under `$MAGPIE_DATA` (CLAUDE.md rule 2: no virtual environments in the tree), because launch.py may rebuild the export venv.
- Measured (random weights and input, `notes/eagle/proto/2026-10-14-nn-timing-torch.py`): one Adam step on 128 tiles of
  64 x 64 x 2 takes 171 ms at 8 threads (747 tiles/s) and 208 ms at 16 threads. 100k generated tiles x 20 epochs = 2M
  tile steps, about 45 min, plus generation (FFT on 96 x 96 windows, cheap; generate on the fly in DataLoader workers
  or pre-generate to scratch, 2M x 2 x 64 x 64 float16 = 33 GB, so on the fly).
- Alternative without PyTorch: hand-written backprop in numpy. Not feasible at 8.8 GFLOP/s.

### 6.3 Runtime inference options

- onnxruntime (CPU provider): already a viewer dependency (launch.py installs it for the subject detector). Measured with
  the tower as an ONNX graph built by the onnx helper, random weights (`notes/eagle/proto/2026-10-14-nn-timing-ort.py`):
  240 x 240 plane px (the pair crop) 15.9 ms on 1 thread, 5.8 ms on 4; 384 x 384 (a 768 px AF box) 41.0 ms on 1 thread,
  10.4 ms on 4. A 7000-frame shoot at one crop per frame: about 2 min on one thread. Linux and Windows wheels exist.
- ncnn: shipped for the detector, Vulkan or CPU. Worth it only for the GPU path; the network is small enough that the
  CPU path of onnxruntime is fine, and ncnn's export path (pnnx) adds a step. Not needed.
- Plain C++ in sharplib: 7 conv layers and 2 1x1 layers are about 200 lines of C++17 with weights in a header. Speed
  near onnxruntime needs im2col + a blocked sgemm or AVX intrinsics; a naive loop would be 5-10x slower. Worth it only
  if the network ships and the onnxruntime dependency becomes a problem (it is optional in launch.py today: without it
  the reading would be off).
- numpy: 237 ms per pair crop on this machine's CBLAS (measured, `notes/eagle/proto/2026-10-14-nn-timing.py`), 4.9
  GFLOP/s. Usable as a fallback for research, not for a shoot.
- FLOPs: 1.20 GFLOP per 240 x 240 crop, 3.07 per 384 x 384 (from the prototype).

## 7. First experiment (at most 1 day of agent work)

Goal: does architecture A, trained on synthetic blur only, rank the Pair Rating frames as well as S1?

Step 0 (data, 1-2 h, sparrow): list the field bursts outside P, G and N; take the top merged11 frame of each (p >= 0.8)
at ISO <= 5000; cut the subject part crop (else the AF box) 512 sensor px; save G1, G2, (a, b), ISO, N per crop to
scratch `magpie-data/_scratch/nn-design/sources/` (npz, copies; RAW files read only). Split sources 90 / 10 by burst
(train / held-out synthetic). Report the counts.

Step 1 (generator, 2 h): the quincunx blur (3.3), noise top-up (3.4), contrast and exposure augmentation; no pattern
noise and no C-RAW emulation in the first run (they are ablations if gap check 3 fails). Gap checks 1 and 4 on the
generator alone.

Step 2 (training, 1-2 h wall): architecture A, NLL + ranking loss, 20 epochs of 100k tiles, PyTorch CPU 8 threads, fixed
seed. The linear control (5.5) on the same generator, minutes.

Step 3 (gap check 2 and 3, 1 h): known blur on the base crops of P; alias residue by D band.

Step 4 (human test, 1 h): export ONNX, run on the 371 frames of P (pair crop) and on G and N (AF box) with onnxruntime;
evaluation script as in 5p (`notes/eagle/proto/2026-10-14-alias-meter-eval.py` pattern, 500 burst-bootstrap draws).

Numbers that decide:
- Go: P pacc >= 0.854 with the paired difference to S1 having CI lower bound > -0.03, or merged11 + S1 + network
  pacc >= +0.02 over merged11 + S1 with CI lower bound > 0; G AUC no worse than merged11 - 0.01 in every ISO band.
- Kill: P pacc < 0.80, or (difference to S1 has CI upper bound < 0 and the combination adds < +0.01).
- Report regardless: pacc_s and auc12 (the sharp end), the per-ISO-band table, gap-check numbers, the linear control,
  and the motion head's static null rate.

## 8. What is derived, checked, cited, guessed

- Checked numerically: the quincunx blur against per-plane blur (section 3.3 numbers); parameter count 84,523; forward
  cost in numpy and onnxruntime; training-step cost in PyTorch CPU (random data).
- Derived: the pair-scale relativity argument (2), the leakage design (5.3), the per-plane alias error mechanism.
- Cited from the project record: S1 and merged11 numbers (5p, 5n), RSR and region numbers (5k), C-RAW comb steps and
  pattern noise (5g), noise model (4), motion confusion (5m).
- Guessed: that a network beats hand-built content-invariant readings at all; the 0.3 log2 tolerance in gap check 2;
  the tile and training budget; the C-RAW emulation's adequacy.
