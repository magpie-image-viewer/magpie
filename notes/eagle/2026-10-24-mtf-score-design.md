# MTF Score *(proposed)*: a frame's own MTF from the RAW against the system MTF. Design and feasibility pilot

eagle, 2026-10-24. Uncommitted. Owner request (2026-10-24): tap into lens-MTF logic (the-digital-picture.com MTF help page,
Olaf / Imatest guidelines) and pivot from pair-fitted models to a physically defined measurement. Follow-ups the same day:
texture paths A and B, and a directional-MTF motion arm head to head with Smear Check.

Label sources:
- u_geo (stack geometry fitted to the owner's picks and anchors): **human-derived**. 59 H + C stacks, 823 frames, all f/5.6.
- N grades (134 local frames, AF box): **human**.
- diag-2026-10 verdicts (`CASES.txt`, 50 frames, camera AF box, not the owner's boxes): **human**, checks only, never a fit
  target.
- Motion rows (owner marks, key-5 tags, near-miss motion grades, diag): **human**. Static stacks: **human-derived**.
- Scene grouping: **agent** (inferred, as in the level study). No agent labels anywhere.

Code:
- Prototype library (numpy, readable, self-test): `notes/eagle/proto/2026-10-24-mtf-score.py`.
- Pilot scripts and outputs: `magpie-data/eagle-mtf/`. Each script is run by path; RAWs are read only.

  | Script | What it does |
  |---|---|
  | `run.py` | the stacks, N and diag |
  | `runmotion.py` | the 1120 motion-study rows |
  | `analyze.py` | the level-study statistics |
  | `extra.py` | floor sharing and within-stack AUC |
  | `envelope.py` | the system-ceiling check |
  | `thresholds.py` | unit and guideline conversions |
  | `levels.py` | physics-threshold levels |
  | `pathb.py` | the fitted texture path |
  | `pilot_mtf.py` | MTF as a Joint Level input |
  | `motion.py` | the head-to-head with Smear Check |

  Outputs: `*.out`, `full.json` / `w8.json` (window 16 / 8 px), `mot16.json` / `mot8.json`.

## 1. Answer

1. **No. An MTF-like measurement on natural content cannot carry the level on its own.** The measurement works:
   - On synthetic edges it recovers MTF50 within 2 % at low noise.
   - On real frames its best edges reach the computed system ceiling exactly: pixel box + 4-spot OLPF at 1 px + exact
     diffraction. Of 1094 well-measured edges, the q99 is 0.88-0.95 of the system MTF50 and the maximum 1.05.

   What it cannot do is tell a soft scene edge from a blurred sharp one. A natural edge's SFR is the system MTF times the
   spectrum of the edge's own profile, and that factor is at most 1. So every edge only gives a **lower bound** on the
   system MTF. The bound is tight only where the target holds a true step, such as an occlusion boundary. Many in-focus
   boxes hold none.
2. **The content offset of the level study survives.** On the in-focus floor across stacks, after the noise term:

   | Reading | Floor spread, octaves of blur |
   |---|---|
   | best-edge MTF50 | 1.17-1.31 |
   | strict-SNR variant | 0.98-1.15 |
   | RAW Edge Width (ew_s) | 1.28 |
   | raw_cut | 0.92 |

   The MTF floor residuals correlate with those of ew_s, raw_cut and one-frame stage B (rho +0.2 to +0.73). The same per-stack
   cause moves them all.
3. **The MTF readings separate no better than the readings already on hand.** Hard cross-stack AUC (D < 2 against D 3-8 px):
   - MTF readings: 0.75-0.86. The best is the strict-SNR variant, 0.861 [0.745, 0.942], on only 289 of 823 frames.
   - Existing readings: fa_tile75 0.866, one-frame stage B 0.863.
   - N sharp-vs-rest AUC: MTF 0.64-0.68 [about 0.50, 0.77], below the 0.74 line. Stage B alone is 0.791.
   - Added to the Joint Level pilot, MTF and texture inputs change the hard AUC by -0.008 to +0.008.
4. **Coverage is the second wall.**
   - Boxes with a valid edge: 52-70 % (16 px window) or 72-78 % (8 px window) below D 12 px. Very blurred boxes: 37-52 %.
   - About a third of the in-focus and a third of the N boxes are **cannot measure**.
5. **Texture fails both ways.**
   - Path A, the spectral MTF against an assumed scene slope, loses the in-stack order: within-stack rho +0.19 to +0.21 on
     texture-only boxes.
   - Path B, the fitted texture estimator self-calibrated on the edge MTF, has a held-out residual of 0.87-1.14 log2 against
     its label. It does not transfer to N and diag (Spearman -0.56 to +0.11), and it inherits the label's content offset.
6. **Motion: the directional-MTF arm loses to Smear Check by a wide margin.**
   - MTF arm: 36-40 of 40 motion rows left at Sharp, 23-70 of 360 false caps.
   - Smear Check: 19 rows left, 11 false caps.
   - Adding the MTF arm to Smear Check saves at most 3 motion rows for 23-91 more false caps. It also falsely detects Case 9
     (R52_0004) with the 16 px window.
   - **The runtime should carry Smear Check, not the MTF arm.**
7. **What to keep.**
   - The physics layer: the units, the exact system MTF, and the equal-disc bridge (section 3). It is checked, cheap, and the
     right reference for any future absolute reading.
   - The envelope check, as a per-body calibration test of the system model (OLPF strength).
   - The edge list as a Details diagnostic.

   Do not build an MTF Score as the level. The spike in section 7 is only worth running if the owner wants the diagnostic;
   my recommendation is to park it.

Plain words for the owner: a lens-test MTF needs a known target, a perfect black-white step. A bird, a branch or a face does
not provide one. A soft feather edge in perfect focus and a crisp edge slightly out of focus give the same curve. Where the
picture happens to hold a crisp boundary, the measurement is excellent: it hits the exact limit the sensor and aperture
allow. But a third of the in-focus targets hold no such boundary, and on the rest the "softest believable" reading still
depends on the scene. It does not beat what the Joint Level design already uses.

## 2. Problem statement

- **Quantity:** the frame's system MTF along the edge normals in the target, M(f, phi), in cycles per sensor px (cy/px;
  sensor Nyquist 0.5). It is to be compared with the ceiling M_sys(f, phi) the body + aperture + pixel can deliver.
- **Observation model per edge** (two green planes G1, G2 at true sensor positions, independent noise var = a m + b):
  - G_k(x) = (E_scene * PSF_lens * PSF_defocus * PSF_motion * OLPF * pixel)(x) + n_k(x).
  - The 1-D edge ESF along its normal has SFR = M_sys(f) M_lens(f) M_def(f) M_mot(f, phi) S_edge(f).
  - S_edge is the edge profile's spectrum relative to an ideal step: |S_edge| <= 1 for a step softened by any non-negative
    kernel.
- **Known per frame:**
  - the noise line (a, b; Frame Noise);
  - black, white and the CFA phase;
  - the f-number (EXIF);
  - the pitch (FocalPlaneDiagonal over the image size; 4.40 um on the R5 Mark II);
  - the crop centre.
- **Unknown:** S_edge for every edge, M_lens (aberrations), M_def, M_mot.
- **Identifiability:** one frame cannot separate S_edge from M_def. Only the bound min over edges of |S_edge| <= 1 is
  available, so the box estimate is an upper envelope over edges of a lower bound.

## 3. Units and physics (derived, then checked numerically in the prototype self-test)

- **lp/mm to cy/px:** f[cy/px] = f[lp/mm] x pitch[mm].

  | Sensor | 10 lp/mm | 30 lp/mm | Nyquist 0.5 cy/px |
  |---|---|---|---|
  | R5 Mark II, 4.39-4.40 um | 0.044 cy/px | 0.132 cy/px | 114 lp/mm |
  | 24 MP full frame, 5.95 um | 0.0595 cy/px | 0.1785 cy/px | 84 lp/mm |
  | R1, 6.00 um | 0.060 cy/px | 0.180 cy/px | 83 lp/mm |

  - Olaf's "30 lp/mm is closest to the Nyquist of 24 MP" is loose: it is 0.36 of that Nyquist.
- **Gaussian edge of sigma s px:** MTF(f) = exp(-2 pi^2 s^2 f^2). MTF50 = sqrt(ln 2 / (2 pi^2)) / s = **0.1874 / s** cy/px
  (numeric check: s 0.5 / 1 / 2 give 0.3748 / 0.1874 / 0.0937).
  - With the pixel box: s 0.4 gives 0.377, s 0.8 gives 0.220, s 1.35 gives 0.136.
- **Uniform disc of diameter D px:** MTF = 2 J1(pi D f) / (pi D f). MTF50 = **0.7052 / D** (checked at D 2, 4, 8); first zero at
  1.2197 / D.
  - So an equal-MTF50 disc is D = 3.76 s, against D = 4 s from the LSF second moment (KB 5be). The two conventions differ by
    0.09 octave.
- **RAW Edge Width (ew_s)** is a Gaussian-equivalent sigma from fine-to-mid cross-gradient energy ratios over all confirmed
  edge px. It is an energy-weighted two-band MTF slope, not a per-edge MTF.
  - In MTF terms, ew_s = 1.35 px (the level study's in-focus median) means an MTF50 of 0.136 cy/px, or 0.54 of the f/5.6
    system ceiling.
  - The best-edge MTF50 of the same in-focus frames reads a median ratio of 0.66 (16 px window) / 0.74 (8 px window).
  - It reads sharper because it takes the upper envelope, not an energy average.
  - Its cross-stack spread is no smaller (point 2 of section 1).
- **Why a real MTF reading shares the in-focus content offset:** the offset is S_edge, the scene's own edge softness.
  e-SFR removes noise (cross MTF), sampling (oversampled ESF on true positions) and edge geometry, but not S_edge. Only a
  target with a known step (ISO 12233) or a scene prior removes it. The study measured shared floor residuals (rho 0.2 to
  0.73 against ew_s, raw_cut, stage B), so the cause is common to all readings, as expected for S_edge.
  - This does not exclude a u_geo px-scale error per stack; neither can be separated on these data.
- **System MTF** (the prototype's `system_mtf`):
  - pixel box sinc(f cos phi) sinc(f sin phi);
  - 4-spot OLPF |cos(pi f d cos phi) cos(pi f d sin phi)| with d = 1 px;
  - exact incoherent diffraction (2/pi)(acos nu - nu sqrt(1 - nu^2)), nu = f lambda N / pitch, averaged over a green weight
    (Gaussian 530 +- 40 nm; inferred shape).

  System MTF50 on the R5 Mark II, at 22.5 deg:

  | f-number | System MTF50, cy/px |
  |---|---|
  | f/2.8 | 0.280 |
  | f/5.6 | 0.252 |
  | f/8 | 0.229 |
  | f/11 | 0.202 |

  - Diffraction alone at f/5.6 has MTF50 0.597; the Gaussian approximation under-predicts the diffraction loss (KB 7a).
- **OLPF measured, not tabled** (`envelope.py`): the upper envelope of real edges matches d = 1 px.
  - Model at f/5.6, d = 1: MTF50 0.252, MTF(0.25) 0.51, MTF(0.375) 0.22.
  - Edges at 0.9 or more of the ceiling: median MTF(0.25) 0.46-0.52 and MTF(0.375) 0.27-0.29.
  - d = 0.8 would give 0.57 / 0.32, d = 0 gives 0.71 / 0.54.
  - So d is 0.8-1.0 px (inferred from 6-22 edges, mostly one frame, R52_1201). That is consistent with an OLPF zero near
    Nyquist. Canon publishes no strength.
- **Physics thresholds.** Olaf's numbers are lens-only bench MTF (Trioptics, aerial image, infinity, wide open), so they are
  modelled as lens = diffraction x disc(D). Values at f/5.6, R5 Mark II, in sensor px (`thresholds.out`):

  | Line | Defocus D, px | System MTF50 ratio |
  |---|---|---|
  | 30 lp/mm at 0.5 ("very sharp"), pixel-level view (0.179 cy/px) | 3.50 | 0.61 |
  | same at 0.3 ("sharp if sharpened") | 4.68 | 0.50 |
  | same at 0.2 ("getting soft") | 5.29 | 0.46 |
  | 30 lp/mm at 0.5, native 0.132 cy/px | 4.91 | - |
  | 30 lp/mm at 0.3, native | 6.43 | - |
  | 30 lp/mm at 0.2, native | 7.24 | - |
  | 10 lp/mm at 0.9 ("punchy"), 24 MP scaling / native | 3.46 / 5.26 | - |
  | 10 lp/mm at 0.75 ("hazy"), 24 MP scaling / native | 7.19 / 10.0 | - |
  | shipped Sharp band edge (S 74), total D 2.05 | 1.65 | 0.86 |
  | shipped likely band edge (S 45), total D 3.37 | 3.14 | 0.66 |
  | shipped soft band edge (S 28), total D 5.41 | 5.27 | 0.46 |
  | owner's line D_tot 3 px | 2.74 | 0.71 |

  - **Olaf's "very sharp" sits at the shipped likely edge.** The guidelines are made for whole-image viewing and are about
    one level more lenient than the project's sensor-limited bands.
  - The bands used in the pilot were fixed from this table before looking: sharp R >= 0.71, likely >= 0.50, soft >= 0.35.

## 4. The method as prototyped

1. **Seeds** (`find_seeds`):
   - mean of the two smoothed green planes;
   - derivative of Gaussian at 3 sensor px;
   - z against the noise line, z >= 6;
   - structure-tensor coherence >= 0.75;
   - non-maximum suppression; up to 80 (16 px window) or 200 (8 px window) seeds.
   - Detection at a coarse scale keeps the selection bias off the fine band. The split-plane alternative (detect on G1,
     measure on G2) is cleaner and untested.
2. **Edge geometry** (`edge_sfr`):
   - An oriented rectangle: half length 16 px; half width 16 px (variant 8 px, with half length 12).
   - Angle and a small bend (sagitta up to 0.77 px) are chosen by the least within-bin SSE of the projected samples.
   - The edge is centred at its 50 % crossing.
3. **ESF, LSF, MTF:**
   - Each plane is binned at 0.25 px on its own true positions.
   - Central-difference LSF, Hamming window, FFT.
   - **Cross MTF^2 = Re(F1 conj F2) / (F1(0) F2(0))**: noise-unbiased, green-pair rule.
   - Corrected for the difference and bin transfers, smoothed over +-0.02 cy/px.
   - MTF50 by a least-squares fit of exp(-ln 2 (f / f50)^p) to MTF^2 over 0-0.5 cy/px, with p from 1 to 3. The first
     crossing of a noisy curve is biased low: -0.35 octave at C / sigma 5, measured.
   - Bootstrap over samples gives the sd of log2 MTF50.
4. **Validity rules:**
   - at least half the expected samples;
   - no clipping (0.95 of white minus black);
   - phase coverage (at most 15 % empty bins near the edge: rejects 0 / 45 / 90 deg degenerate edges);
   - contrast C / sigma >= 4;
   - two-sided clearance: each plateau flat within 12 % of C, plateau chi2 <= 2.5, no excursion past either plateau over
     15 % of C plus 3 bin sd (rejects lines, bars and halos);
   - whole-rectangle chi2 <= 2 (one-dimensional);
   - edge centred within 0.25 of the half width.
5. **Pooling** (`pool_edges`):
   - box MTF50 = the sharpest credible edge (largest log2 MTF50 - 1 sd, over edges with sd <= 0.5);
   - median and top-3 also stored;
   - **cannot measure** when no edge qualifies.
6. **Outputs:**
   - MTF50 (cy/px) and MTF at 0.125, 0.25 and 0.375 cy/px (Nyquist/4, /2, 3/4);
   - R = MTF50 / M_sys50;
   - D_eq: the disc that, cascaded with the system, gives the MTF50;
   - D_tot: the same against pixel + OLPF only, comparable with u_geo;
   - per-edge normal angle and the radial angle, so tangential / sagittal pooling is possible (not used: one centre crop
     per stack).
7. **Texture spectrum** (`texture_spectrum`):
   - Hann-windowed G1 x G2 cross spectrum with G2 phase-shifted onto G1;
   - one Hermitian half, axis lines out;
   - Re X in 5 radial bands from 0.02 to 0.22 cy/px;
   - log-log slope over 0.04-0.16.
   - Path A (`texture_mtf50`): MTF_tex = sqrt(P f^2 / (P0 f0^2)), that is, scene alpha fixed at 2.

**Synthetic self-test** (12 angles from 3 to 83 deg, Bayer greens at true positions, Poisson-Gaussian noise):

| Blur, true MTF50 | C 800, ISO 100-like | C 400, ISO 6400-like, C / sigma 4.9 |
|---|---|---|
| Gaussian 0.6 px, 0.281 | 0.283 (sd 0.06) | 0.287 (sd 0.37) |
| Gaussian 1.0 px, 0.180 | 0.179 | 0.167 |
| Gaussian 2.0 px, 0.093 | 0.096 | 0.095 |
| disc 3 px, 0.222 | 0.221 | 0.210 |
| disc 6 px, 0.116 | 0.117 | 0.112 |

- Valid edges: 10-11 of 12.
- At C 300, ISO 12800-like (C / sigma 2.4): rejected by the contrast rule.
- The sd of 0.15-0.37 log2 at C / sigma 5 over a 32 px edge agrees with KB 5a.

## 5. Pilot results (1007 frames, 0 errors, 1.1-1.2 s per frame in numpy)

All numbers below are recomputed from the RAWs. Bootstraps run over stacks (300 draws) or N bursts (1000).

### 5.1 Coverage (boxes with a valid edge)

| u_geo band | 16 px window | 8 px window |
|---|---|---|
| D < 2 | 40/73 (55 %) | 53/73 (73 %) |
| D 2-3 | 33/60 (55 %) | 44/60 (73 %) |
| D 3-6 | 67/99 (68 %) | 71/99 (72 %) |
| D 6-12 | 97/138 (70 %) | 108/138 (78 %) |
| D > 12 | 237/453 (52 %) | 167/453 (37 %) |
| N | 76/134 (57 %) | 101/134 (75 %) |
| diag | 39/50 (78 %) | 45/50 (90 %) |

- By ISO, 16 px window: < 1600 59 %, 1600-5000 84 %, >= 6400 54 %.
- Main rejections (16 px): low contrast 12.6 k, busy plateau 7.8 k, plateau slope 6.5 k, off centre 4.1 k, phase coverage
  3.9 k seeds.

### 5.2 Separation on the u_geo stacks (same statistics as the level study)

| Reading | n (stacks) | rho pooled | rho within stack | floor sd, blur octaves | easy AUC [CI] | hard AUC cross-stack [CI] | within-stack hard AUC |
|---|---|---|---|---|---|---|---|
| MTF best edge, 16 px | 474 (52) | +0.63 | +0.88 | 1.31 | 0.879 [0.80, 0.94] | 0.787 [0.68, 0.88] | 0.848 |
| MTF median edge, 16 px | 474 | +0.72 | +0.84 | 1.18 | 0.904 | 0.819 [0.69, 0.90] | 0.890 |
| MTF best, SNR >= 8, 16 px | 289 (42) | +0.66 | +0.84 | 1.15 | 0.905 | **0.861** [0.745, 0.942] | 0.882 |
| MTF best edge, 8 px | 443 (56) | +0.53 | +0.71 | 1.17 | 0.851 | 0.771 [0.68, 0.85] | 0.855 |
| MTF best, SNR >= 8, 8 px | 277 (45) | +0.63 | +0.80 | 0.98 | 0.886 | 0.836 [0.74, 0.91] | 0.909 |
| Texture path A (tex_mtf50) | 788 (59) | +0.49 | +0.62 | 0.65 | 0.887 | 0.793 [0.69, 0.87] | 0.921 |
| tex_r2 (band 0.07-0.11 / 0.02-0.04) | 816 | +0.21 | +0.73 | 0.49 | 0.796 | 0.842 [0.77, 0.91] | 0.874 |
| Texture path B (fit on the edge label) | 823 | +0.75 | +0.85 | 1.23 | 0.917 | 0.779 [0.71, 0.85] | |
| log2 ew_s (baseline) | 740 | +0.39 | +0.89 | 1.28 | 0.861 | 0.815 [0.73, 0.89] | 0.784 |
| raw_cut (baseline) | 823 | +0.79 | +0.91 | 0.92 | 0.931 | 0.803 [0.74, 0.87] | 0.918 |
| one-frame stage B u (baseline) | 823 | +0.31 | +0.90 | 0.96 | 0.896 | 0.863 [0.79, 0.94] | 0.749 |

- The same frames only (16 px window, 474 frames with an edge), hard AUC: MTF best 0.787, ew_s 0.853, raw_cut 0.826, stage B
  0.877. **On its own frames the MTF reading is the weakest.**
- Texture-only frames (no valid edge, 349):
  - path A: within-stack rho +0.21 (1 of 22 stacks >= 0.8). Its cross-stack AUC of 0.894 [0.795, 0.962] rests on
    differences between stacks, not on blur. Killed.
  - raw_cut keeps within-stack rho +0.71 to +0.83 there.
- **Absolute scale, no fit** (u_mtf_tot - u_geo, 16 px window):

  | u_geo band | Median | q10 to q90 |
  |---|---|---|
  | D < 2 | +1.07 | +0.44 to +2.55 |
  | D 2-3 | +1.14 | |
  | D 3-6 | +1.02 | |
  | D 6-12 | +0.14 | |
  | D > 12 | -0.61 | |

  - In-focus D_tot median 3.7 px. The slope is about 0.6: scene softness at the sharp end, selection of the sharpest
    surviving edge at the blurred end.
  - The 8 px window: +0.92 near focus and -1.35 past 12 px.
- **Levels with the physics bands** (R >= 0.71 / 0.50 / 0.35, fixed before the run), percent of measured frames, sharp /
  at least likely:

  | u_geo band | 16 px window | 8 px window |
  |---|---|---|
  | D < 2 | 42 / 70 | 55 / 81 |
  | D 2-3 | 18 / 48 | 27 / 68 |
  | D 3-6 | 13 / 25 | 27 / 48 |
  | D 6-12 | 7 / 14 | 11 / 30 |
  | D > 12 | 0 / 2 | 4 / 22 |

  - Plus "cannot measure": 33 / 20 of the 73 in-focus frames.
  - Against the level study's criteria, D < 3 pooled:
    - 16 px window: of measured, 32 % sharp and 60 % at least likely; counting cannot-measure as not sharp, 17 % / 33 %.
      It fails D < 3.
    - 8 px window: of measured, 42 % / 75 %. It fails D < 3, D 3-6 (27 % sharp) and D > 6 (11-30 % at least likely).
  - The shipped S rule on D_tot instead: D < 2 of measured 10 % sharp (16 px) / 25 % (8 px). Too strict, because D_tot
    carries the +1 octave offset.
- **Joint Level pilot + MTF / texture inputs** (`pilot_mtf.py`, ridge lambda 3, LOSO 18 scenes):

  | Arm | Hard AUC | Floor sd | Stacks with rho >= 0.8 |
  |---|---|---|---|
  | base | 0.829 | 0.77 | 45/59 |
  | + MTF | 0.821-0.825 | 0.76-0.78 | 42-43 |
  | + texture | 0.837 | 0.71 | 34 |
  | + both | 0.828-0.831 | 0.71-0.72 | 37-39 |

  No arm gains.

### 5.3 N (human) and diag (human, checks only; camera AF box, not the owner's boxes)

- **N, sharp vs rest AUC:**

  | Reading | n | AUC [CI] |
  |---|---|---|
  | MTF best, 16 px | 76 | 0.671 [0.507, 0.768] |
  | MTF best, 8 px | 101 | 0.640 [0.503, 0.765] |
  | path A | 106 | 0.468 |
  | path B | 134 | 0.686-0.709 |
  | ew_s | 134 | 0.725 |
  | raw_cut | 118 | 0.742 |
  | stage B alone | 134 | 0.791 |

  - Physics bands on the 8 px window: of 67 measured human-sharp frames, 53 sharp, 7 likely, 6 soft, 1 very soft. Of 30
    human-slight frames, 19 read sharp, so it does not discriminate.
  - On the 16 px window, 8 of 47 human-sharp frames read very soft (17 %; the K4 line is 3 %).
- **Diag** (8 px window, physics bands):
  - Pass: R52_2191 sharp; R52_1262 sharp > R52_1261 soft (order right); R52_0609 likely > R52_0608 soft (order right).
  - Owner-sharp frames off: R52_0010 soft, R52_0031 soft, R52_0348 soft, R52_1145 very soft, R52_1343 soft, R52_1966 very
    soft.
  - Not measured: R52_0805, R52_2193 (the narrow eye box was not available; AF box used), R52_1969.
  - The 16 px window reads nearly every owner-sharp diag frame very soft (MTF50 0.03-0.10 against 0.28): their AF boxes
    hold only soft large-scale edges that pass the clearance rules.

### 5.4 Fitted texture path B (owner's request)

- **Label:** u_mtf_tot of the frames with a valid edge, from 589 frames (stack, N, diag). It is a measurement: no picks, no
  u_geo, no grades.
- **Features:** tex_r2..r4, spectral slope, raw_cut, tdf, tdm, Ln, and Ln x r2 and Ln x cut.
- **Fit:** ridge, LOSO by scene (N by burst).
- **Held-out residual against the label:** 0.87 log2 (16 px label; label sd 1.04, R2 0.28-0.30) and 1.14 (8 px label;
  R2 0.16).
  - Stacks: 0.70-0.88, Spearman +0.53 to +0.65.
  - N: 1.45-1.71, Spearman -0.13 to +0.11.
  - diag: 1.10-1.34, Spearman -0.25 to -0.56.
- **Against u_geo:** hard AUC 0.73-0.78, floor 1.23-1.29 octaves. With the S rule it calls 0 of 73 in-focus frames sharp
  (16 px label). **The content offset is inherited through the label. Killed.**
- **Regions** (an edge in one part of the box labels the texture next to it): not tested. It only creates more training rows
  for the same biased label, and it adds a same-depth assumption. At runtime, inside one frame, it gives nothing the edge
  does not already give. A burst-level version would be burst relativity, which the one-shot rule bans.

## 6. Motion: the directional-MTF arm against Smear Check (owner: wait for the MTF research)

**Arm** (`motion.py`):
- Edges binned by normal orientation (4 x 45 deg).
- Per bin, the steepest credible edge (the PSF bounds the steepest edge of each orientation).
- Per orthogonal pair, a = the log2 MTF50 difference, se = hypot of the bootstrap sds.
- Detected at a >= log2(100/74) and a / se >= 3; undecidable without both bins.
- "Local" variant: an edge needs an orthogonal edge within 128 px.

**Rows:** the motion study's rows, joined exactly as its `analyse2.py`. 40 motion rows read Sharp one-frame, 360 non-motion
Sharp frames. Smear Check reproduced: 19 / 11.

| Detector (cap at likely) | Motion rows left at Sharp (of 40) | Non-motion Sharp capped (of 360) | ISO >= 6400: motion left (of 8) / false caps (of 248) |
|---|---|---|---|
| none | 40 | 0 | 8 / 0 |
| shipped (JPEG), from the motion study | 27 | 10 | n/a |
| **Smear Check (arm S or arm R)** | **19** | **11 (3.1 %)** | 8 / 0 |
| MTF global, 16 px | 39 | 38 (10.6 %) | 7 / 26 |
| MTF global OR Smear Check, 16 px | 18 | 49 (13.6 %) | 7 / 26 |
| MTF local, 16 px | 40 | 23 (6.4 %) | 8 / 13 |
| MTF local OR Smear Check, 16 px | 19 | 34 (9.4 %) | 8 / 13 |
| MTF global, 8 px | 36 | 70 (19.4 %) | 5 / 41 |
| MTF global OR Smear Check, 8 px | 16 | 76 (21.1 %) | 5 / 41 |
| MTF local, 8 px | 36 | 32 (8.9 %) | 6 / 18 |
| MTF local OR Smear Check, 8 px | 17 | 43 (11.9 %) | 6 / 18 |

- **Why the arm fails:**
  - States on the motion rows: undecidable 28-34 of 40. Valid edges exist in only 16-25 of 40 boxes, and rarely in two
    orthogonal bins.
  - Different orientations are different content, so S_edge differs by orientation. It is the same content anisotropy that
    killed the global Edge Rose.
  - The per-edge bootstrap sd sees sampling noise only, not that edge-to-edge content scatter, so z is inflated: 26-41 false
    caps at ISO >= 6400.
  - Case 9 (R52_0004): detected by the 16 px global arm (A 1.90, z 12.3), a false cap. With the 8 px window it is 'not'.
    R52_0009 (owner motion): 'not' in both.
- **Recommendation: the runtime carries Smear Check.** The MTF arm is killed as a cap.
- **Interface kept for a future detector:** the e-SFR edge list per target, with each edge's position, normal angle phi,
  MTF50, sd, SNR, contrast, the MTF at 0.125 / 0.25 / 0.375 cy/px, and the fitted shape p. A smear predicts
  M(f, phi) = M0(f) sinc(f L cos(phi - psi)). Its first zero along the smear, f = 1/L, is the length cue: unused here, too
  few edges.

## 7. Bounded sparrow spike (only if the owner wants the diagnostic; my recommendation is to park it)

**Name:** Edge MTF *(proposed)*. A Details diagnostic, not a score input.

**Step 0 (sample first; stop and report):**
1. Port `find_seeds`, `edge_sfr` (cross MTF, fit MTF50, validity rules) and `system_mtf` to sharplib C++17 as one export.
   - Input: the full-decode mosaic window and the noise line.
   - Output: the edge list plus box pool, state, R, D_eq.
   - Bit-for-bit numpy reference: the prototype.
2. Run it on 3 H stacks, 3 C stacks and the diag folder.
3. Check:
   - per-edge MTF50 within 1 % of the prototype on the same seeds;
   - same valid-edge count;
   - time per 480 px target.

**Acceptance** (held out; recomputed from the RAWs; no pair rows, as briefed):
1. **Envelope (calibration):** on frames at f/5.6 and ISO < 6400, the q99 of the per-edge ratio over edges with
   SNR >= 20 and sd <= 0.15 lies in [0.85, 1.10]. Reported per body and lens when other bodies arrive (R1, R6 Mark III:
   pitch from EXIF; no table).
2. **Level** (only if anyone proposes to use it for the level): the level study's criteria (D < 3: at least 50 % sharp and
   at least 80 % at least likely; D 3-6: at most 25 % sharp; D > 6: at most 10 % at least likely; D > 12: at least 80 % very
   soft), with "cannot measure" counted as a failure of the sharp criteria; and N AUC >= 0.74, with human-sharp at very
   soft <= 3 %. **This pilot fails all of these** with either window.
3. **Coverage:** valid edge in >= 80 % of targets at D < 6 px. The pilot has 55-73 %, so it fails.
4. **Diag** (check only): list per frame; never tuned.

**Kill** (any one): envelope q99 outside [0.8, 1.2] (system model wrong); in a Joint Level refit, hard AUC gain < +0.02 or
floor sd gain < 0.1 octave (the pilot shows -0.008 / +0.01); a C++ cost per target above the RAW Edge Width pass.

## 8. Checked, derived, cited, guessed

- **Checked numerically:**
  - the Gaussian and disc MTF50 constants;
  - the system MTF50 values;
  - the synthetic recovery table;
  - the first-crossing low bias (-0.35 octave at C / sigma 5) and the fit's removal of it;
  - every pilot number (scripts above, 1007 + 1119 rows, 0 errors);
  - the Smear Check reproduction (19 / 11).
- **Derived:**
  - the lower-bound property (|S_edge| <= 1 for a step softened by a non-negative kernel);
  - the equal-MTF50 disc D = 3.76 s;
  - the conversion of Olaf's lens-only guideline into defocus px.
- **Cited:** the PDF (the-digital-picture.com, Help/MTF.aspx: Olaf guidelines, bench lens MTF, 10 lenses, 4 rotations,
  infinity focus); pitch and OLPF presence (KB 7).
- **Inferred:**
  - OLPF d 0.8-1.0 px (envelope of 6-22 edges, mostly one frame);
  - the green spectral weight;
  - S_edge (scene softness) as the cause of the shared floor: likely, but not separated from a u_geo scale error;
  - "true occlusion steps are missing in many in-focus boxes": from rise widths of 9-20 px on in-focus frames whose best
    edge reads 0.03-0.10 cy/px.
- **Not tested:**
  - the split-plane detection;
  - longer edges (sd falls as 1/sqrt(length));
  - per-mask ROIs;
  - the owner's own boxes on diag;
  - other apertures (all stacks at f/5.6);
  - regional texture calibration;
  - tangential / sagittal pooling (one crop position per stack).
