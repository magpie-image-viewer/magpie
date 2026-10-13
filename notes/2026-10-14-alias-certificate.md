# Alias certificate and alias focus map (eagle, 2026-10-14)

Follow-up to `notes/2026-10-14-alias-meter-spike.md` (KNOWLEDGE 5p). Label source: the user's own Pair Rating picks
(picks-5.csv, **human**), as the pair-scale blur D per frame in `_scratch/r1-weights/frames_u.csv`. merged11 p is the
runtime Fusion Score on the AF box. No agent labels.

## 1. Answer

- **Certificate ("alias tiles in the region => sharp"): kill.**
  - Alias tiles are present in 94 % of pair crops (k >= 1), including most soft frames. Precision P(D < 3 px) is
    0.68 at k >= 1 and 0.80 at k >= 8, against a base rate of 0.655.
  - At ISO < 1600 the certificate has no information: precision 0.51-0.57 against a base rate of 0.50. Soft frames
    (D >= 4.5 px) still have a median of 67 certain tiles out of 225 in the crop.
  - Against merged11 at 0.82, confirmation adds +0.012 purity [-0.002, +0.027] and promotion costs -0.04 purity. The
    certificate certifies 82 % of the "likely" frames, so promotion is close to lowering the cut.
  - Tie-breaker: on the AF box it fails, 0.650 [0.44, 0.82]. On the pair crop it passes at 0.90, but it is no better
    than S1 on the same crop (0.875 on the same pairs). The runtime has no pair crop.
- **Focus map: yes, as a display aid at ISO < 6400.** The alias map traces the focal plane, the depth slice that is in
  focus, whatever object lies in it.
  - On frames below 3 px, the alias density peak falls in the pair crop 0.52 of the time. A random location does so
    0.09 of the time, and the S1 peak 0.14. The alias tiles are 3.1x enriched in the crop; the top S1 tiles 2.5x.
  - AF-miss items:
    - Item 15: the map is a horizontal band of grass through the AF point, which is the focused object, with the bird
      on it.
    - Item 40: the map lands on the leaves and twigs at the focus distance, and it moves with the focus from frame to
      frame.
    - Item 8 (ISO 12800): the map is speckle. Only the sharpest frame (2.4 px) has a small cluster on the crow's neck.
- **Runtime defect (display):** the false-tile rate on real frames depends on brightness and texture. It is not the
  nominal 0.2 %. The fix is in section 5.

## 2. Data and protocol

- Frames: `in_fits` = 1 of frames_u.csv, 377 frames in 40 bursts (with item 2) or 371 in 39 (without). D < 3 px: 247;
  D < 2 px: 185.
- Exclusions are those of pair-sets/README and KNOWLEDGE 5n.
- All frames are C-RAW, 14 bit (`Quality`, `RawBitDepth` of the merged11 cache).
- The tile test is the runtime `field/aliasmap.py tiles()` (branch alias-map, imported read-only from the worktree): 16
  plane-px tiles, one-sided z >= 3.
- Noise model: `framenoise.measure_file` (a, b_g), the same as in 5p.
- Regions:
  - c: the pair crop of picks-5 (the burst's last crop plus the frame's registration), 480 sensor px, decoded with 32
    px of margin, 225 tiles.
  - b: the AF box of the merged11 run, a square of 256-768 px grown by 32 px, as libview's region R.
  - f: 2048 px around the AF box; the whole active area for items 8, 15 and 40.
- Run: `notes/eagle/proto/2026-10-14-alias-cert-run.py`.
- Evaluation: `...-alias-cert-eval.py` (1000 burst-bootstrap draws) and `...-alias-focusmap-eval.py` (also draws the
  PNGs).
- Outputs, in `<magpie-data>/_scratch/alias-cert/`: `frames.csv`, `maps/*.npz`, `eval.txt`, `eval-no2.txt`,
  `focusmap.txt`, and `focusmap-item{8,15,40}.png`.

## 3. Certificate

### 3.1 Precision and recall (item 2 in; 95 % burst-bootstrap CI)

Pair crop (c):

| rule | ISO band | certified share | P(D<3) | P(D<2) | recall D<3 |
|---|---|---|---|---|---|
| k >= 1 | all | 0.94 | 0.680 [0.58, 0.76] | 0.510 | 0.972 |
| k >= 2 | all | 0.87 | 0.717 [0.63, 0.80] | 0.541 | 0.955 |
| k >= 4 | all | 0.79 | 0.768 [0.67, 0.85] | 0.579 | 0.923 |
| k >= 8 | all | 0.70 | 0.802 [0.70, 0.89] | 0.608 | 0.854 |
| share >= 0.10 | all | 0.56 | 0.833 [0.73, 0.92] | 0.643 | 0.709 |
| k >= 4 | < 1600 | 0.95 | 0.525 [0.32, 0.71] | 0.328 | 1.000 |
| k >= 4 | 1600-5000 | 0.79 | 0.797 [0.68, 0.90] | 0.580 | 0.909 |
| k >= 4 | >= 6400 | 0.71 | 0.878 [0.74, 0.96] | 0.735 | 0.915 |
| share >= 0.10 | 1600-5000 | 0.56 | 0.928 [0.86, 0.98] | 0.711 | 0.744 |
| share >= 0.10 | >= 6400 | 0.45 | 0.921 [0.83, 0.98] | 0.794 | 0.617 |

Base rates: P(D<3) 0.655 overall; 0.50 at < 1600, 0.70 at 1600-5000, 0.68 at >= 6400.

AF box (b):

- k >= 4: precision 0.725, recall 0.951.
- k >= 8: precision 0.779, recall 0.883.
- At ISO < 1600, k >= 8: precision 0.525. At ISO >= 6400, k >= 8: precision 0.888, recall 0.840.

Without item 2 (371 frames), all numbers stay within 0.01. For example, crop k >= 1 precision is 0.683 and recall
0.980.

### 3.2 Against merged11 at the sharp cut 0.82 (y = D < 3 px)

- merged11 alone: purity 0.894 [0.79, 0.96], reach 0.648.
- Confirmation, sharp and certified (crop k >= 4): purity 0.909, dPur +0.015 [+0.001, +0.031], reach 0.607. 92 % of
  merged11-sharp frames are certified anyway. Without item 2: +0.012 [-0.002, +0.027].
- Promotion, likely (0.45-0.82) and certified, moved to sharp:
  - crop k >= 4: purity 0.854, dPur -0.040 [-0.084, +0.006], reach +0.231 [+0.14, +0.33];
  - box k >= 4: purity 0.854, reach +0.251.
  - The promoted frames have purity 0.76. Of the 91 likely frames, 75 are certified (crop k >= 4). The 16 uncertified
    have purity 0.50 [0.00, 0.84]. So promotion is close to lowering the cut toward 0.45, which KNOWLEDGE 5n already
    prices (cut 0.67: purity 0.874, reach 0.838).
- By ISO band (crop k >= 4):
  - 1600-5000: promoted purity 0.833, dReach +0.33.
  - >= 6400: dPur confirmation +0.022 [-0.002, +0.064].
  - < 1600: no change, because every frame is certified.
- Tie-breaker: pairs inside one burst, both frames in the same merged11 level, one certified and one not,
  |du| > 0.28:
  - crop k >= 4: 60 pairs, 9 bursts, 0.900 [0.87, 1.00];
  - box k >= 4: 80 pairs, 16 bursts, 0.650 [0.44, 0.82];
  - box share >= 0.02: 0.596 [0.33, 0.78].
  - Side check on the same pairs (a direct recount, 56 crop and 66 box pairs; the counts differ slightly from the
    evaluation script):
    - crop: certificate 0.893, S1 on the crop 0.875, merged11 p 0.571;
    - box: certificate 0.727, S1 on the box 0.742, merged11 p 0.621.

### 3.3 Rules and kill criteria (stated before the numbers, then applied)

- Confirmed-sharp flag (sharp and certified):
  - Criteria: purity >= 0.95, dPur CI lower bound > 0, and at least half of the sharp frames flagged.
  - Result: 0.909 and +0.015 [+0.001, +0.031], or [-0.002, +0.027] without item 2. **Fails.**
- Promotion (likely and certified, moved to sharp):
  - Criteria: purity of the union >= 0.88, dPur CI lower bound >= -0.03, and dReach >= +0.05 with CI lower bound > 0.
  - Result: purity 0.854, dPur lower bound -0.084. **Fails.**
- Tie-breaker:
  - Criteria: on the runtime region (AF box), accuracy >= 0.65 with CI lower bound > 0.5 and at least 50 pairs, and
    better than S1 on the same region.
  - Result: 0.650 [0.44, 0.82], and S1 0.742 on the same pairs. **Fails.** The crop passes only because it is S1 by
    another name.
- Verdict: **kill** the flag in every form.

### 3.4 Why it fails (derived, partly inferred)

- Alias power does not stop at a blur. It decays smoothly. On the synthetic, A2 at 3 / 4.5 px is 0.014 / 0.003,
  against 0.12 sharp (5p).
- Detection depends on SNR, so "certain tiles exist" means "some beyond-Nyquist content above the noise". At low
  noise that holds well past 3 px.
- At ISO < 1600 the soft frames carry certain tiles at a rate that grows with texture: by S1 quintile 0.009 / 0.16 /
  0.49 / 0.56 / 0.42 of tiles, 33 % overall (D >= 4.5 px, 16 frames).
  - Part of this is real residual alias.
  - Part is probably noise outside the model in D. C-RAW codes each Bayer plane separately with wavelet
    quantisation, so the quantisation error is independent between G1 and G2 and larger where coefficients survive,
    which is texture (inferred; the 5p tile regression gives k 1.10 at ISO < 1600).
  - The two causes are not separated here: every frame is C-RAW.

## 4. Focus map

### 4.1 Metrics

- Region f (2048 px around the AF box, or the whole frame) on frames with alias excess >= 3, where the certain tiles
  number at least 3x the nominal false-alarm count.
- Targets: the pair crop and the AF box, each grown by 64 px.
- hitA: the peak of the 5 x 5-tile count of certain tiles lies inside the target.
- hitS: the same for the peak of the 5 x 5 mean of S1 (the "sharpest tile" by an existing reading).
- enr: the share of the certain tiles, or of the top-n S1 tiles, inside the target, divided by the target's area
  share.

### 4.2 Results

| frames | target | base | hitA | hitS | enrA | enrS |
|---|---|---|---|---|---|---|
| D < 3 px (239, 38 bursts) | crop | 0.089 | 0.523 [0.38, 0.65] | 0.138 [0.05, 0.25] | 3.10 [2.41, 3.94] | 2.45 [1.79, 3.12] |
| D < 3 px | AF box | 0.109 | 0.485 [0.35, 0.63] | 0.159 | 3.68 [2.67, 4.86] | 2.85 |
| D >= 3 px (112, 31 bursts) | crop | 0.080 | 0.143 | 0.080 | 1.54 | 1.77 |
| D >= 3 px | AF box | 0.100 | 0.277 | 0.179 | 2.67 | 2.68 |

- Without items 8, 15 and 40, the D < 3 crop hitA is 0.558 and enrA 2.78.
- On sharp frames, the alias peak finds the judged region about 4x more often than the S1 peak. S1 peaks on
  high-contrast texture anywhere, and the alias needs focus.
- The median distance from the alias centroid to the crop centre is 281 px. The centroid is diluted by the rest of
  the focal plane, so use the peak or the tile set, not the centroid.
- On soft frames the map loses the crop: hitA 0.14, near the base rate.

### 4.3 AF-miss items (PNGs `focusmap-item{8,15,40}.png`)

The panels show the sharpest, the median and the softest frame. Magenta: certain tiles. Green: pair crop. Yellow: AF
box. Circles: the alias peak (magenta) and the S1 peak (cyan).

- Item 15 (ISO 1600; the pair crop is on the AF point in the grass):
  - The certain tiles form a horizontal band of grass through the AF point and the wagtail, which is the depth of
    field.
  - In R52_7870 (5.5 px at the crop) the band moves up, onto the bird's head and back.
  - The crop holds 7-11 % of the alias tiles. The peaks fall elsewhere on the band, so hit = 0, but the map is right:
    the focus is the band.
- Item 40 (ISO 2500; the pair crop is on a leaf; the bird is in branches):
  - The map marks the objects at the focus distance: lower-left leaves, the branch below the bird, single twigs. It
    moves between frames: on the leaf near the crop in the 2.2 px frame, on the branch and the bird's back at 6.5 px,
    on a far-right twig at 10.5 px.
  - The bird is never the densest area. The map answers "where did the focus go", not "is the bird sharp".
- Item 8 (ISO 12800, motion, miss-all):
  - 294-517 certain tiles per whole frame, 3.4-6x the nominal false count. They are speckle, densest on the bright,
    flat out-of-focus background at the top.
  - Only R52_0990 (2.4 px) shows a small cluster on the crow's neck next to the crop.
  - No focal plane is visible: at this ISO the map has no signal.

## 5. Runtime note: the false-tile rate depends on brightness

The rate of certain tiles on soft high-ISO frames (all >= 6400 frames with D >= 4.5 px; 345,818 tiles), by luminance
quintile: 0.0019 / 0.0048 / 0.0061 / 0.0089 / 0.0255.

- Item 8 alone: 0.003 to 0.024.
- The nominal rate is 0.002 (1 % per frame overall).
- The rate rises with signal level on flat areas such as sky. The likely cause is a shot-noise slope a slightly too
  low for D at high m, or gain non-uniformity and C-RAW (inferred, not separated).
- Proposed for the Alias Map layer (display only; magpie decides):
  1. Calibrate per frame: fit k(m) on the low-S1 tiles of the region, mean D^2 / varD by luminance bin, and divide.
  2. Or draw only tiles with at least one certain 8-neighbour (cluster rule). The false-cluster rate is then about
     8 p^2, so 3e-4 at p = 0.006.
- Expected effect: item 8 loses its sky speckle; the bands of items 15 and 40 stay, because they are contiguous.
- Kill criterion for the fix: on frames with D >= 4.5 px at ISO >= 6400, the drawn-tile rate falls to <= 0.3 % in
  every luminance quintile, while the D < 3 crop hitA stays >= 0.50.

## 6. What is derived, checked, cited, guessed

- Measured: all tables, from **human** labels.
- Derived: why a detection certificate depends on SNR and has no fixed blur threshold.
- Inferred: C-RAW per-plane quantisation as part of the low-ISO excess and of the bright-area false tiles; not
  separable here, because every frame is C-RAW.
- Guessed: none of the numbers.
- Visual judgements of items 8, 15 and 40 are eagle's reading of the PNGs (agent judgement, not a label).
