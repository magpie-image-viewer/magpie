# Sharpest Region: a whole-frame RAW blur map, a content-matched relative blur, and a pairwise rating protocol

eagle, 2026-10-12. Research only, numpy prototypes, nothing in the runtime changed. Labels: the user's own grades are
marked **human**; eagle's own visual reading is marked **agent**; physical labels from a controlled shoot are "setup
labels". Units: sensor px (one photosite) unless stated; half px = one Bayer-plane sample; D = Blur Scale disc diameter
in sensor px at 100 %; s = Gaussian-equivalent edge width (sigma) in sensor px.

## 1. Answer first

- **An absolute blur in px from one frame works on step edges and on broadband texture, and not on feathers.** The
  whole-frame Sharpest Region map (RAW Edge Width energies per 16 x 16 block, a 256 px tile map, the sharpest credible
  connected region, read on held-out blocks) recovers a known defocus disc on synthetic scenes (D 1.5 / 3 / 4.5 / 6 / 9
  read 1.6 / 3.1 / 4.6 / 6.6 / 9.8, quadrature model checked). On real frames the feather texture is off the model:
  the pooled energy ratios fit no edge or power-law profile (L1 1.0, L2 0.5-0.65), so the plain solve pins every
  sharpest region at the table floor (0.40 px, the same floor where x_E sits on every sharp frame of burst 46).
  With an on-model gate the reading is honest but noisy at ISO 10000-12800 (se 0.2-0.9 log2 per region) and does not
  separate burst 46's soft frames (section 4). On the human sets it ranks far below merged11 (within-burst pair accuracy,
  854: 0.553 whole frame, 0.610 inside the AF box, against 0.927; near-miss: 0.564 / 0.646 against 0.846). Killed as a
  frame reading. The whole-frame region lands below or beside the bird on most frames of
  burst 46.
- **Relative blur on the same registered patch works on any content, feathers included**: the Registered Spectral Ratio
  (G1 x G2 cross power of frame X over that of frame Y on the same patch; the scene cancels, the noise bias is zero)
  fits a defocus disc D between the two frames. On real data a known disc added to R52_0961 is recovered exactly
  (1.5 / 3.0 / 5.95 for 1.5 / 3 / 6). On synthetic scenes it resolves D >= 3 at ISO 400 (2.75 +- 0.24) and D >= 4.5
  at ISO 3200; **D 1.5 (the Sharp limit) is not resolvable from a 512 px patch at any ISO** (0.5-0.7 +- 0.7-1.0).
  On the near-miss bursts (every frame against every other on the AF-box patch, no reference frame, no machine input)
  the mean relative disc is sharp -0.9 px, slight +2.1, soft +6.5 (**human** v2 grades), the first reading here on
  the user's px scale; within-burst pair accuracy 0.813 against merged11 0.944 on the same rows (-0.131 [-0.186,
  -0.058]), coverage 0.72.
- So the sensor does resolve the Slight / Soft boundary (3 / 6 px) on a single patch pair, and the Sharp / Slight
  boundary (1.5 px with the Airy disc in quadrature: 2.1 px at f/7.1) only from many edges or with the user's eye. The
  standing rule "anchored to what the sensor can resolve" puts the strict Sharp limit at the edge of what any single
  measurement here can certify at ISO >= 3200.
- **Rating protocol: pairwise forced choice, within a burst, on registered crops of the same part, with known-blur
  anchors in the same comparison graph** (the burst's best crop blurred by Blur Scale discs). The anchors convert the
  Bradley-Terry strengths to px directly, so no comparison across content (feathers against a branch) is ever needed.
  Simulated observer (75 % correct at a 0.35 log2 step, a guess to be measured on Set 1): **about 10 judgements per
  frame** (200 per 20-frame burst including anchors) give the frame's disc within x1.12 (median), burst rank rho 0.95,
  and the Blur Scale grade right on 80 % of frames. Six bursts are about 1200 judgements, about one hour in 10-minute
  sessions.
- I agree with the user's content-matching rule. Same-part registered pairs belong to "where did focus land on the
  bird" and to the px scale (through the anchors). Sharpest-region crops belong to the machine side only (a scale and
  a "the camera could resolve this" check per frame), not to the rating page.
- **Comparison crops**: equalise the noise of the two crops first (raise the cleaner one to the noisier one's noise in
  RAW units), then one shared noise-model Wiener shrink (a trous B3, 2 levels, k 0.5). Without the equalisation the
  ISO leaks into the judgement completely (proxy observer 1.00 / 0.00 depending on the shrink strength); with it the
  leak is 0.29-0.42 against 0.50 (24 synthetic pairs, within about 2 se). k 0.5 / 2 levels keeps 71 % (dead leaves) and
  58 % (fine texture) of the finest-level signal at ISO 12800; k 1 / 3 levels keeps only 46 % / 23 %, too destructive.
- Sharpest or softest: **sharpest**. The softest area of almost every frame is bokeh, which says nothing about focus.
- Cost: the whole-frame map in numpy is 13-17 s per 45 MP frame per core (decode 0.12-0.29 s); a C++ port of the same
  kernels is estimated at 0.3-0.6 s per frame on one core (guess, from the RAW Edge Width port ratio), about 3-6 minutes
  per 7000-frame shoot on 16 threads. The Registered Spectral Ratio is two 256 x 256 FFTs per pair (about 5 ms numpy):
  cheap enough for every frame against its burst's best.

## 2. What exists

- **Focus Map** (`field/focusmap.py`): Detail Contrast p per 512 px chunk of the JPEG. A p, not a px; JPEG-side.
- **Defocus Map / Defocus View / Lens Floor**: sigma per 4 px cell from the range ratio. Excluded by the user
  (2026-10-07); the ratio saturates for sharp edges (KNOWLEDGE 5, proto check 8). The RAW defocus map scored 0.65.
- **Stack Map**: which shot of a manual-focus stack is sharpest per Focus Map chunk. Relative, display only.
- **Band Detail, Texture Map**: display maps of the library's band energies in the box.
- **RAW Edge Width** (`field/rawedge.py`): s in sensor px from G1 x G2 cross-gradient energies at 0.6 / 1.5 / 3.0
  half px, on the AF window only. Its pooled widths are off the user's px scale (854 graded-sharp median disc 4.4 px)
  and x_E sits at the 0.40 px floor on every sharp frame of burst 46.
- **Reference Swatches** (`field/blurscale.py`): a sharp crop of the shoot blurred by the Blur Scale discs, noise
  matched. This is the anchor generator the rating protocol needs (section 6).
- Nothing gives a whole-frame RAW blur in px. The prototype of section 3 is new.

## 3. Method A: Sharpest Region map (single frame, edge model)

Prototype `notes/eagle/proto/2026-10-12-sharpest-region.py` (map and region), `...-run.py` (real frames),
`...-diag.py` (why real frames hit the floor), `...-eval.py` (human sets).

Observation model: G_k = (scene * PSF) sampled at the plane positions + n_k, var(n_k) = a m + b_k, n_1 and n_2
independent. PSF = pixel box (sigma 0.29) * OLPF (4-spot, sigma about 0.5, inferred) * lens * Airy (0.42 lambda N_eff /
pitch) * defocus disc (D / 4 per axis). Widths add in variance: s^2 = s0^2 + s_airy^2 + (D / 4)^2.

Estimator:
1. Edge evidence per tile (8 x 8 blocks of 16 half px = 256 sensor px): RAW Edge Width's confirmed core (both green
   planes above a per-plane z against a m + b, directions within 30 degrees, threshold from the opposed-direction FDR),
   threshold chosen per tile, band = core dilated 5 half px. Flat or noise-only tiles have no core: "no reading", never
   "soft".
2. Cross energies per block at the three scales (zero-mean noise term).
3. Width of a block set: ratios of POOLED energies through the step table and the profile-exponent guard
   (`rawedge.solve`), jackknife se over blocks. Gate (new): the pooled energies must fit the profile family with
   exponent p >= 0.45 and a width inside the table, else no reading (`on_model`).
4. Region: checkerboard split of the blocks. Selection on one parity: seeds = the 8 tiles with the smallest
   y + 1 se; each seed grows a connected region (8-neighbours whose width is within 0.35 log2 or 2 joint se of the
   region, at most 6 tiles = 0.4 MP, one depth plane); the region with the smallest pooled y + 1 se wins. The reading
   uses the other parity only, so the selection cannot pick noise that happened to look sharp.
5. Scale: D_eff = 4 sqrt(max(s^2 - s0^2, 0)), graded against sqrt(L^2 + airy^2), L = 1.5 / 3 / 6 (the Blur Scale's
   eff_limits). s0 (pixel, OLPF, lens; not in the file) is calibrated per body, lens and f-number from Set 1 position 0,
   or as the folder's 10th percentile of region s over frames the user graded sharp.

### 3.1 Synthetic checks (derived, checked numerically)

Dead-leaves scene (radius density r^-3, levels 200-1400 DN), rendered at 4x oversampling through pixel box, 4-spot OLPF
(d 1 px), Gaussian 0.45 px (lens + Airy) and an anti-aliased disc; R5 Mark II noise a = 2.63 ISO / 1000, b from the
Dark Strip table; 512 x 512 sensor px pooled (`probe1`, ISO 400, 3 seeds):

| D | s read | predicted sqrt(0.765^2 + (D/4)^2) | D_hat = 4 sqrt(s^2 - s(0)^2) |
|---|---|---|---|
| 0 | 0.765 | (floor; model 0.73) | 0 |
| 1.5 | 0.862 | 0.851 | 1.59 |
| 3 | 1.087 | 1.035 | 3.09 |
| 4.5 | 1.403 | 1.354 | 4.70 |
| 6 | 1.780 | 1.708 | 6.43 |
| 9 | 2.575 | 2.381 | 9.79 |

The quadrature model holds within 3-8 % (slight over-read of large discs: the disc's OTF is not Gaussian). The
dead-leaves profile exponent reads p 1.05-1.06: the p guard handles power-law texture.

### 3.2 Real frames: the floor and the gate

`...-diag.py` on R52_0961 (sharp) and R52_0962 (soft; **human** soft, burst-46 note), ISO 10000:
- The sharpest regions read L1 = ln(E_f / E_m) 1.03 / 0.99 with L2 0.52 / 0.65. A step at the table's sharp end has
  L1 0.84 and L2 0.69; a power-law texture with p 1 has L2 about 1.4. No member of the family has more fine energy and
  less mid-to-coarse fall: the content is band-limited fine texture (feather barbs, a few px period) or aliasing. The
  solve clips p to 0.5 and s to 0.40: **every real "sharpest" region hits the table floor**, sharp or soft. The
  sharpest-tile search finds such content first because it maximises L1. This is the same floor where x_E sits on
  every sharp frame of burst 46, and a single-frame version of the round-3 "texture energy is not width" failure.
- Shared noise is not the cause: on tiles without an edge core, the fine-scale G1 x G2 cross mean is -0.02 / +0.007 of
  the auto power (z -2.5 / +1.0).
- With the gate (on-model only), 451-468 of about 700 tiles keep a reading, but the bird's feather tiles mostly drop
  out, and the region readings at ISO 10000 have se 0.11-0.39 log2 (section 4).

Real-data result tables on the human sets: section 7.

## 4. Burst 46 (park1/101EOSR5, R52_0961-0983, ISO 10000-12800)

Method A (gated, held-out blocks), s in sensor px: whole-frame region / region inside the AF box grown by one tile.
- 0961 (sharp, **agent** and model): 0.69 (se 0.27) / 1.11 (0.32)
- 0962-0964 (soft, **human**): 1.19 (0.11) / 1.12 (0.39); 1.13 (0.11) / 1.37 (0.20); 1.05 (0.25) / 0.99 (0.51)
- 0965-0972 (slight, **agent**): whole frame 0.49-1.31, box 0.43-1.54, 0969 no reading
- 0973-0983 (sharp, **agent**): whole frame 0.49-1.17, box 0.45-1.41
- The whole-frame region lies below the AF box (tile rows 13-16, JPEG y 3330-4350; branch or foliage, not checked
  visually) on 15 of 22 frames, and on the right or top of the frame on the others.
- The box region does not separate 0961 from 0962-0964. Verdict on burst 46: Method A fails at
  ISO 10000-12800 on this content; the subject mask's verdict (the user accepts it) stands.

Method B (section 5) on the belly patch (JPEG 3962-4218 x 2678-2934), R52_0961 as Y:
- 0962: D 5.5 (registration NCC 0.91, k 0.95); 0963: 6.45 (0.85, 1.01); 0965: 6.8 (0.89, 0.99); 0964: NCC 0.65
  (rejected); 0968 and 0976: NCC about 0 (the bird moved; rejected).
- The soft frames read 5.5-6.5 px of extra blur on the belly against 0961, consistent with the **agent** 3-5 px on
  the head only in direction. 0965 (agent slight on the head) reads 6.8 on the belly: the belly sits in another depth
  plane once the bird turns, and fluffy belly feathers move. The wing patch gave inconsistent answers (wing motion).
  Lesson: Method B needs the same part, rigidly registered (NCC >= 0.8), preferably the head.

## 5. Method B: Registered Spectral Ratio (two frames, same patch, any content)

Prototype `notes/eagle/proto/2026-10-12-registered-ratio.py`.

Observation model: for the same scene patch in frames X and Y, C(f) = G1 x G2 cross power (G2 phase-shifted onto the G1
positions; noise term zero mean) = |S(f)|^2 |H(f)|^2 k. The scene spectrum cancels in R(f) = C_X / C_Y = k |H_X / H_Y|^2.
A shift of the patch cancels in F[G1] conj(F[G2]), so registration only has to bring the same content into the Hann
window (integer half px).

Estimator: radial bins up to the plane Nyquist (0.25 cycles per sensor px), bins with z >= 3 in both frames, fit
ln R = ln k + 2 ln |2 J1(pi D f) / (pi D f)| over f < 1 / D (before the disc's first zero), grid in D, k in closed form;
the fit is run both ways (X relative to Y and Y relative to X) and the positive one is kept. J1 by quadrature (numpy).
Registration: phase correlation of low-passed G1 (sigma 2 half px, so the blur difference does not move the peak),
then the normalised correlation of the aligned low-passed overlap as the content check.

Checks:
- Real known blur (R52_0961, ISO 10000, wing patch, disc applied per Bayer plane): 1.5 / 3 / 6 read 1.50 / 3.00 / 5.95,
  k 1.00. Checked numerically.
- Synthetic dead leaves, 256 half px patch, 4 seeds, Y at D 0 (checked numerically):
  - ISO 400: D 1.5 0.70 +- 0.72, D 3 2.75 +- 0.24, D 4.5 4.33 +- 0.19, D 6 5.85 +- 0.14
  - ISO 3200: 0.53 +- 0.91, 1.85 +- 1.23, 3.79 +- 0.59, 5.43 +- 0.50
  - ISO 12800: 0.60 +- 1.04, 1.45 +- 1.53, 2.88 +- 1.83, 4.56 +- 1.55
  - Biased low at low SNR (the high bins drop out first). The Sharp limit (1.5) is below the resolution of one patch at
    every ISO; 3 px at ISO <= 400 on one patch, 4.5-6 px up to ISO 3200.
- Narrow-band content (two sinusoids) gives no reading (fewer than 3 bins with signal). Real feathers are broadband
  enough (9 bins at ISO 10000).
- se from the SSE curvature is not reliable yet (it reads 0.6-1.6 px where the seed scatter is 0.2-0.7). Use the
  jackknife over sub-patches in the next round.

What happens when the bird turns: the patch content changes, the NCC falls (0.46-0.76 on the moving wing, about 0 after
the bird moved), and a pose change also moves the patch to another depth. Rule: rigid registration NCC >= 0.8 on the
low-passed patch, else consensus of 64 half px sub-patches (median shift, sub-patches within 4 half px of it, at
least half of them); else the pair is not measured. For the human page a turned head is still the same part: the user
can compare it, the machine cannot.

## 6. Rating protocol (for magpie; sparrow can build from this)

### 6.1 Why pairs, and which pairs

- Humans rank two crops of the same content far more reliably than they grade one crop on an absolute scale; the user
  reports his grades and eyesight as the limit. Pairs remove the absolute anchor from the eye and put it in the
  anchors.
- Content matching (the user's rule, agreed): a pair always shows the same part. Three kinds:
  1. **Frame pairs**: two frames of one burst, registered crops of the same part (head first, else the detector's part
     box, else the AF box). Answers "which frame has the sharper bird".
  2. **Anchor pairs**: a frame's crop against the burst's best crop blurred by a known disc (Blur Scale px; Reference
     Swatches' disc and Noise Matching). Answers "is this frame sharper than D px". Gives the px scale per burst.
  3. **Cross-burst pairs**: not needed for the scale (anchors calibrate each burst). Optional, only for a consistency
     check, matched by detector part and a texture class (radial cross-power slope and fine-to-mid ratio within 0.2),
     at most 5 % of the judgements.
- Sharpest-region crops do not go to the page: their content is whatever is sharpest (often a branch). They serve the
  machine side: the frame's resolvable-detail check and the anchor base (the burst's best crop).
- Sharpest or softest: sharpest. The softest area is bokeh on nearly every frame.

### 6.2 Crop pipeline (per pair)

1. Decode the full RAW (no pruning) of the part box plus 64 sensor px; black from the Dark Strip; a from Frame Noise.
2. Register the second frame to the first (section 5 rule); reject below NCC 0.8 (frame pairs only).
3. Equalise noise in RAW units: scale crop A to crop B's mean level (gain g; noise becomes (g a_A) m + g^2 b_A), then
   add white Gaussian noise of variance (a_hi - a_lo) m(x) + (b_hi - b_lo) per Bayer plane to the cleaner crop. Within
   a burst at equal ISO this is a no-op.
4. Denoise both crops with the same shrink, per Bayer plane, before demosaic: undecimated B3-spline wavelet, J levels,
   d' = d max(0, 1 - k v_j / E_loc), v_j = g_j (a_eq m + b_eq), E_loc the 5 x 5 mean of d^2, m the coarsest approximation.
   Parameters by the equalised relative noise r = sqrt(a m + b) / m at the crop's median m:
   - r < 0.02 (about ISO <= 800 at mid grey): no shrink
   - 0.02-0.06 (ISO 1600-6400): J 2, k 0.5
   - > 0.06 (ISO >= 8000): J 2, k 0.5, plus the View Pass guided chroma filter
   - Never k 1 / J 3 (erases 54-77 % of the finest level at ISO 12800, synthetic).
5. Demosaic (MHC), camera matrix, one fixed tone curve (RAW View), no sharpening (USM changes small-blur contrast
   non-linearly; both crops would get it, but it hides the difference the pair is about).
6. Anchors: the burst's best crop (Method B smallest D against the others, ties by RAW Detail) blurred in linear light
   by discs D_a in {1.0, 1.5, 2.1, 3.0, 4.2, 6.0} px (Blur Scale `blur`), then steps 3-5 with the anchor's noise
   re-added to the frame's level (the blur removes noise; `blurscale.add_noise` logic). Anchor D_eff = sqrt(D_a^2 +
   D_base^2), with D_base the best frame's own disc (the floor; from Set 1 or 0 by definition of the burst's best).
7. Size: 384 x 384 px at 100 % per crop, side by side with a 16 px gap, left/right randomised; the page shows 100 % and
   200 % (no upscaling filter: nearest).

Synthetic check of steps 3-4 (`2026-10-12-pair-crops.py`, single plane, 256 px, 12-24 seeds, proxy observer = larger
level 1 + 2 detail energy):
- Same content, D pairs 0 vs 1.5, 1.5 vs 3, 3 vs 6: proxy accuracy 1.00 raw and denoised at ISO 400-12800, both
  shrink settings: the ranking survives. (The proxy sees the same content and pools 65 k px: a ceiling, not a human.)
- Finest level kept (projection on the clean level 1, D 0): k 0.5 / J 2: 0.95 / 0.82 / 0.71 (dead leaves, ISO 400 /
  3200 / 12800), 0.92 / 0.73 / 0.58 (fine texture); k 1 / J 3: 0.90 / 0.65 / 0.46 and 0.84 / 0.46 / 0.23.
- Residual error sd (out / in): k 0.5 / J 2 0.85 / 0.70 / 0.62; k 1 / J 3 0.78 / 0.57 / 0.42.
- ISO leak, same content at D 1.5, ISO 400 crop against ISO 12800 crop, share where ISO 400 reads sharper: without
  equalisation 0.00 (k 0.5: the noisier crop's residual grain reads as detail) or 1.00 (k 1: the shrink erases the
  noisy crop's detail); with equalisation 0.29 / 0.42 (dead leaves / texture, 24 seeds; 0.50 is no leak; the dead
  leaves value is about 2 se low: watch it on Set 1).

### 6.3 Pairing logic

Per burst: items = frames with a registered part crop + 6 anchors.
- Start: each frame against its two neighbours in the machine order (Method B D, else merged11 p) and against the 1.5
  and 3.0 anchors.
- Then adaptive: the pair with the largest p (1 - p) under the current Bradley-Terry fit, at most 2 judgements per
  pair, each frame at least 4, about 20 % anchor pairs, 5 % repeats of earlier pairs (self-consistency), no two
  consecutive items from the same pair. Refit every 5 judgements (Newton, under 1 ms at n 26).
- Stop per burst at 10 judgements per frame, or earlier when every frame's grade is settled (posterior P(grade) >=
  0.9 under the anchor map).
- Order across bursts: interleave bursts so no burst's pairs run more than 20 in a row (fatigue and adaptation).

### 6.4 Page

Extend `viewer/anchor.html` rather than build a new page: it already shows one image per item with keyed answers,
saves on every key, supports going back, and takes its keys from `config.json`. Changes:
- Keys: Left `1` / ArrowLeft-free key `A`, Right `2` / `L`, "can't tell" `3` / Space. Keep ArrowLeft for "back".
- The item image is the side-by-side composite (server-built); `C` shows context for both frames.
- Adaptive pairing needs the server to choose the next item: new endpoint `GET /api/next` (returns id) instead of the
  fixed `order.txt`; `POST /api/rate` unchanged plus `rt_ms` (response time).
- The server is `core/anchor_rate.py` (standalone, research side). Its default port 8053 is one of the user's reserved
  viewer ports: change the default to 8110-8119 (or require `--port`).
- Alternative: a `pair` mode in `analysis-scripts/rater/raterkit` (phone page, registry, burst-level analysis). Prefer
  it if the user rates on the phone; anchor.html is for the desktop at 100 %.

### 6.5 Storage

`<scratch>/pairs/<round>/`:
- `items.json`: id -> {burst, frame_a, frame_b (or anchor D), part, crop boxes, registration shift and NCC, ISO,
  equalised noise (a_eq, b_eq), shrink (J, k), left/right assignment}.
- `picks.csv`: id, pick (left / right / tie), ts, rt_ms, session. Append only; the last row of an id wins (as now).
- Analysis output `bt.json`: per burst the strengths, their covariance diagonal, the anchor map (c0, c1), per frame
  log2 D_eff with se and the Blur Scale grade probabilities, the repeat consistency.
- Label source: **human** pairwise judgements; anchors are setup labels.

### 6.6 Bradley-Terry fit (numpy, `2026-10-12-pair-bt.py`)

- P(i over j) = e^{t_i} / (e^{t_i} + e^{t_j} + nu sqrt(e^{t_i + t_j})), tie probability with the same denominator
  (Davidson, nu 0.5 fixed or fitted); prior t ~ N(0, 3^2); Newton on the penalised log-likelihood with the exact
  Hessian; covariance = inverse of minus the Hessian.
- px scale: weighted least squares t = c0 - c1 log2 D_eff on the anchors; frame log2 D_eff = (c0 - t) / c1 with a
  delta-method se. c1 is the user's own discrimination slope (logits per log2 unit): it is measured, not assumed.
- Simulation (observer 75 % correct at a step of W log2 units; 20 frames with D_eff 1.6-7 px; 6 anchors; 8 runs):

| W | judgements (per frame) | median abs error of log2 D (factor) | rank rho | grade agreement |
|---|---|---|---|---|
| 0.25 | 120 (6) | 0.22 (x1.17) | 0.94 | 0.72 |
| 0.25 | 200 (10) | 0.12 (x1.08) | 0.97 | 0.83 |
| 0.35 | 120 (6) | 0.21 (x1.16) | 0.93 | 0.67 |
| 0.35 | 200 (10) | 0.16 (x1.12) | 0.95 | 0.80 |
| 0.35 | 300 (15) | 0.15 (x1.11) | 0.96 | 0.82 |
| 0.50 | 300 (15) | 0.15 (x1.11) | 0.92 | 0.76 |

  W is a guess. Measure it first on Set 1 (section 7.2): the user's discrimination step decides the budget.
- Size: 10 judgements per frame. A first round of 6 bursts (about 120 frames) is about 1200 judgements; at about
  3 s each, one hour in six 10-minute sessions.

Kill criteria for the protocol:
- Repeat consistency below 0.75 on the 5 % repeats: the user cannot do it reliably at this crop size; stop and
  enlarge the crops or drop the "can't tell" option.
- Anchor map not monotone (c1 <= 0 or a bootstrap c1 CI that includes 0) in more than one burst of six: the anchors do
  not look like the frames (blur model or noise matching wrong).
- The user's accuracy on Set 1 known pairs (0 against 6 mm, about 1.5 px) below 0.75 at ISO 6400: the Sharp limit is
  below what his eye resolves on these crops; widen it in px rather than collect grades the eye cannot support.

## 7. Evaluation

### 7.1 (a) Physics checks: done in sections 3.1 and 5 (synthetic quadrature; real known blur on R52_0961).

### 7.2 (b) The controlled slide stacks (`notes/2026-10-12-capture-protocol.md`, Set 1; setup labels)

When the stacks arrive, per ISO and codec, with the feather patch, the slanted edges and the textile as fixed boxes:
1. Method A on the slanted-edge and newspaper boxes: s against sqrt(s0^2 + (d/4)^2), d the disc from the slide
   position, s0 from position 0 at ISO 100 lossless. Report the error of log2 s and its sd per ISO. Expected (derived):
   the Sharp step (position +-6 mm, d 1.5 px) changes s by 0.16 log2 at f/7.1.
2. Method B on the feather patch: each position against position 0 at the same ISO and codec: fitted D against d.
   Report bias and sd per ISO; the smallest d resolved at 90 % pair accuracy (0 vs +-3, +-6, +-9 mm).
3. Method A whole-frame region: must land on the board (the plane in focus) at position 0, and read "no reading" on
   the grey patch at every ISO.
4. The user's pairwise judgements on Set 1 (human; the answers are known): pairs of positions at the same ISO, 0 vs 3,
   6, 9, 12 mm and +-x against each other; 20 judgements per step and ISO band (low / 6400 / 12800) = about 300. Fit
   the psychometric function in log2 d: this measures W and the user's own Sharp threshold, which then sets the anchor
   ladder and the budget of 6.6.
5. Front against back at equal |d|: the readings must agree (no sign effect).
Kill: Method A error of log2 s above 0.15 at ISO <= 3200 on the slanted edges (it fails at its own case); Method B
cannot order 0 against 9 mm (2.2 px) at ISO <= 3200 in 90 % of pairs.

### 7.3 (c) Existing human sets (854 set, v1 grades; near-miss set, v2 grades)

Scripts: `2026-10-12-sharpest-region-eval.py` (Method A), `2026-10-12-registered-ratio-nm.py` (Method B). Metric: within-
burst binary pair accuracy (sharp against not sharp, **human** grades), burst-bootstrap 95 % CI, and the paired
difference against merged11 (m11; 854 leave-one-burst-out logits, near-miss shipped constants) on the same rows.

Near-miss set (v2 grades, 13 bursts, 200 frames, 747 pairs):
- m11: 0.846 [0.739, 0.961]; AUC 0.857.
- Method A, whole-frame region: 0.564 [0.378, 0.734] (coverage 0.90), vs m11 -0.280 [-0.451, -0.162]. All blocks of the
  region: 0.580. Region inside the AF box + 1 tile: 0.646 [0.484, 0.795], vs m11 -0.204 [-0.371, -0.095].
  ISO >= 10000: whole frame 0.615, box 0.665 (m11 0.844). ISO < 10000: 0.437 / 0.599 (m11 0.850).
- Method A widths by grade (held-out, sensor px, median [q25, q75]): whole frame sharp 0.87 [0.66, 1.05], slight 0.91
  [0.72, 1.04], soft 1.34 (n 4); box region 0.96 / 1.00 / 1.28. Sharp and slight overlap completely.
- The whole-frame region touches the AF box (+1 tile) on 106 of 242 frames (burst 46 and near-miss).
- **Method B, every frame against every other frame of its burst on the AF-box patch** (384 px, NCC >= 0.8, no
  reference frame, no machine reading): 0.813 [0.748, 0.919] on 411 pairs (coverage 0.72, median 7 partners), m11 on
  the same rows 0.944 [0.909, 0.994], difference -0.131 [-0.186, -0.058]. The mean signed relative disc by grade:
  sharp -0.92 px [-2.39, +0.51] (n 102), slight +2.05 [+0.27, +3.50] (n 37), soft +6.46 [+5.87, +6.95] (n 4). Monotone,
  and in px it falls where the v2 grade definitions put it (slight 1.5-3, soft 3-6 px over the best frames). It is the
  first reading here whose number means the user's px, but it ranks worse than merged11 (the AF-box patch mixes the
  bird with the background and the box drifts across parts; frames that fail registration are the moving ones).

854 set (v1 grades, 835 rows, 5472 pairs; m11 0.927 [0.901, 0.948]):
- Method A whole-frame region: 0.553 [0.490, 0.636] (coverage 0.95; AUC 0.659), vs m11 -0.377 [-0.438, -0.293].
- Region inside the AF box + 1 tile: 0.610 [0.509, 0.744] (AUC 0.703), vs m11 -0.316 [-0.416, -0.178].
- ISO 1600-5000: whole 0.552, box 0.594 (m11 0.930). ISO >= 6400: whole 0.556, box 0.700 (m11 0.915). ISO < 1600 has no
  mixed burst.
- The whole-frame region touches the AF box (+1 tile) on 548 of 1035 frames (all three sets).

Verdict on (c): Method A as a frame sharpness reading is killed (kill criterion: below RAW Edge Width's own 854
within-burst level, about 0.83-0.89, in every band; it sits at 0.55-0.70). Its numbers are not wrong as physics on
on-model edges; the frames' sharpest on-model content is mostly not the bird, and feathers are off-model. Method B is
the candidate for the px scale, on registered same-part patches.

### 7.4 (d) Burst 46: section 4.

## 8. Cost at runtime (45 MP, R5 Mark II)

- Full decode: 0.12-0.29 s per frame (crxfast, measured here, one thread).
- Method A map, numpy: 13-17 s per frame per core (measured, 5 workers; median 17.2 s over 1113 frames): six Gaussian-derivative filters on 11 MP planes,
  the per-tile threshold search, dilation, three cross maps. C++ (the RAW Edge Width export already has every kernel):
  estimated 0.3-0.6 s per frame on one core (guess: numpy-to-C++ ratio about 25-40 on the box version), 3-6 minutes
  per 7000-frame shoot on 16 threads. Cheap skip: tiles whose detection-scale z never passes 3 (most of a bokeh frame)
  need no cross maps.
- Region pick: 0.35-0.65 s numpy (jackknife per tile); C++ or vectorised, a few ms.
- Method B: per pair two 256 x 256 FFTs and a 241-point grid fit: about 5 ms numpy. Every frame against its burst's best
  crop on the same part: negligible next to the decode, but it needs the part boxes and registration (5-10 ms).
- Crops for the rating page: decode of two part windows (0.02-0.05 s each, window decode), shrink 20-50 ms numpy per
  384 px crop: interactive.

## 9. Derived, checked, measured, guessed

- Derived and checked numerically: the quadrature model on synthetic dead leaves (3.1); Method B on synthetic scenes
  and on real known blur (5); the shrink and equalisation checks (6.2); the Bradley-Terry simulation (6.6).
- Measured on real frames: the floor mechanism (L1 / L2 of the regions, the shared-noise null) on two frames; burst 46
  with both methods; section 7.3 on the human sets.
- Derived, not checked: the checkerboard split removes the winner's curse of the region selection (the self test of
  `2026-10-12-sharpest-region.py` sections B-D was stopped for time; only the pooled `probe1` table of 3.1 ran).
- Guessed: the OLPF strength (sigma 0.5) and the lens Gaussian (0.45 incl. Airy) of the synthetic PSF; W (the user's
  discrimination step); the C++ cost.
- Not modelled: demosaic-correlated luma noise in the crop check (single plane); motion blur (Method B's disc model
  reads motion as a disc; a smear needs the Smear Ellipse).

## 10. Next steps (proposals for magpie)

1. Set 1 of the capture protocol, then 7.2 items 2 and 4 first: they decide W, the anchor ladder and whether the
   1.5 px limit is visible to the user.
2. Head-part registration across a burst from the detector's part boxes (Part Stage) and Method B against the burst's
   best frame, on the near-miss bursts with head grades: within-burst pair accuracy against merged11.
3. Build the pair page (6.4) on one near-miss burst as a pilot (about 200 judgements) before Set 1 arrives; it tests the
   page and gives a first W from the repeats.
