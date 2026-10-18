# RAW Noise (rb_sn) against a black-strip noise input (eagle, 2026-10-18)

Labels: the owner's pair picks (**human**) and the pair-fit blur u of the R frames (derived from the owner's picks and
anchors, **human**-derived). No agent label enters a number here. Scores: `ps3|t22|merged12b|g15|rgd7` (main `f10bcb0`).
Prototypes: `notes/eagle/proto/2026-10-18-blackstrip-*.py` (PROTOTYPE, not runtime code).

## 1. Answer

- **rb_sn is not contaminated by texture.** It is a correct reading of the noise of the box's RAW grey. It moves inside a
  burst because the box's own signal moves: the AF box changes place and size (192 to 1941 px on burst R52_9494..9510)
  and lands on a black starling (median green signal 47 to 108 DN above black) in some frames and on bird plus bright sky
  (371 to 554 DN) in others. The Scoring Tone puts every box median at linear 0.18, so a dark box gets a large gain and its
  noise in tone units is large. The flattest blocks sit in deep shadow on some frames (grey 29 to 43, where the sRGB
  slope is 3.3 to 4.8 times the slope at mid grey) and on sky on others (grey 230 to 242, 0.4 times).
- A noise prediction **at the box's own signal** from the frame's optical-black strip (b) and Frame Noise slope (a)
  reproduces rb_sn within -0.21 to +0.53 log2 on this burst. So it is just as content-dependent: the burst spans 2.06
  stops at ISO 640 and 1.61 stops at ISO 800.
- Only a noise input **at a fixed reference exposure** (the sensor's state: ISO, gain, aperture gain, read noise) is flat
  inside a burst (0.04 to 0.05 stops) and tracks ISO monotonically (ISO 100 to 51200, section 3).
- On the owner's pairs every noise input agrees within half a point of merged12b, except no noise at all:
  - on the judged crops (2382 pairs): -0.7 [-1.3, +0.0];
  - on the AF box at ISO 6400 and above: -7.2 [-14.7, -0.5].
  Ln is needed for its interaction terms across ISO. Its variation inside a burst carries almost nothing.
- **Recommendation: replace, then refit.** Do not drop the term.
  - Replace rb_sn as the Ln input by the black-strip reference noise sn_ref (V4 below).
  - Refit stage B on it, with its own s0, lo and hi: on the shipped constants sn_ref sits at the lo clip for ISO up to
    about 1000.
  - Keep rb_sn as a stored reading and as the Noise Ceiling's input.
  - This removes the owner's complaint (R52_9502: -1.55 logit from Ln 1.88 at ISO 800; with sn_ref every frame of the
    burst has the same Ln) at no measurable cost on the pairs.
  - The change is unmerged and needs the owner's validation results first.

## 2. Cause on R52_9494..9510 (ISO 640 / 800, 400 mm f/5.6 1/2000, R5 Mark II; card, read only)

The RAW Noise reading (sharplib `src/kernels_impl.inl`, the noise_sigma block) works like this:

- It splits the box into 16 px blocks on the Scoring-Tone grey and drops blocks with more than 16 clipped px.
- It keeps the flattest quarter by mean local range.
- In each kept block it takes sd(Y - G_1(Y)).
- rb_sn is the median of those values / 0.62.

The block map is `field/heatlib_box.noise_map`; renders are in `<scratch>/rawnoise-blackstrip/burst/*-blocks.png`.

| frame | ISO | box px | m_G DN | rb_sn | sn_pred | log2(rb/pred) | used-block grey | used-block range | tone factor | sn_ref |
|---|---|---|---|---|---|---|---|---|---|---|
| 9494 | 800 | 192 | 107 | 7.65 | 5.32 | +0.52 | 67 | 57.5 | 1.98 | 1.36 |
| 9495 | 800 | 1912 | 421 | 2.41 | 2.31 | +0.06 | 242 | 7.8 | 0.40 | 1.32 |
| 9496 | 800 | 1912 | 433 | 2.34 | 2.28 | +0.04 | 240 | 7.6 | 0.40 | 1.32 |
| 9497 | 640 | 1941 | 391 | 2.13 | 2.15 | -0.01 | 235 | 6.9 | 0.41 | 1.17 |
| 9498 | 640 | 1941 | 371 | 2.13 | 2.22 | -0.06 | 229 | 6.8 | 0.43 | 1.17 |
| 9499 | 640 | 618 | 60 | 7.92 | 7.40 | +0.10 | 88 | 65.0 | 1.43 | 1.19 |
| 9500 | 640 | 618 | 47 | 8.71 | 8.99 | -0.05 | 93 | 57.2 | 1.34 | 1.19 |
| 9501 | 640 | 618 | 51 | 8.32 | 8.29 | +0.01 | 91 | 55.2 | 1.37 | 1.19 |
| 9502 | 800 | 618 | 86 | 7.74 | 6.34 | +0.29 | 76 | 75.6 | 1.69 | 1.36 |
| 9503 | 800 | 618 | 97 | 7.62 | 5.90 | +0.37 | 70 | 77.3 | 1.87 | 1.35 |
| 9504 | 800 | 618 | 553 | 1.80 | 2.08 | -0.21 | 196 | 5.8 | 0.52 | 1.36 |
| 9505 | 800 | 611 | 195 | 5.17 | 3.92 | +0.40 | 37 | 21.7 | 3.73 | 1.36 |
| 9506 | 800 | 597 | 243 | 4.77 | 3.38 | +0.50 | 32 | 21.4 | 4.36 | 1.36 |
| 9507 | 800 | 597 | 263 | 4.64 | 3.22 | +0.53 | 30 | 23.8 | 4.63 | 1.36 |
| 9508 | 800 | 597 | 285 | 4.30 | 3.09 | +0.48 | 29 | 22.5 | 4.77 | 1.36 |
| 9509 | 640 | 597 | 170 | 4.81 | 3.77 | +0.35 | 35 | 24.0 | 4.02 | 1.20 |
| 9510 | 640 | 597 | 176 | 4.59 | 3.66 | +0.33 | 42 | 36.7 | 3.27 | 1.21 |

Column notes:

- m_G: the green median in the box, DN above the frame's black level.
- sn_pred: section 3.
- Tone factor: the sRGB slope at the used blocks' median grey over the slope at mid grey (118).
- rb_sn re-measured equals the viewer's values within 0.07. The pool a was filled for 9494 and 9499 to 9502, whose own
  Frame Noise failed the contam gate, as the runtime does.

What the blocks land on:

- **High frames (9499 to 9503, 618 px box on the head):** the flattest quarter are dark feathers with white spots (range
  55 to 77, against 7 on sky). The predicted flat-field noise at those blocks' own grey is 0.82 to 0.98 times the
  measured value, so the texture adds no measurable noise. At 47 to 97 DN of signal (read sigma about 8 DN, shot sigma
  10 to 15 DN) the grain is far above the feather detail.
- **Low frames (9495 to 9498, a 1912 to 1941 px box over bird and sky; 9504):** the flattest quarter is sky at grey 196
  to 242, where the tone slope is 0.4 to 0.5 times mid grey.
- **Middle frames (9505 to 9510):** the dark throat at grey 29 to 43, tone factor 3.3 to 4.8, partly offset by a 2 to 3
  times brighter box median.

The red bar on 9502 is a true high noise of the box grey (a black head under a bright sky, about 8 stops below the sky).
It is not an estimator fault. Whether the Fusion Score should penalise a frame for where its AF box landed is a model
question, not a measurement one (section 5).

## 3. The inputs tested (all from the file: Dark Strip, Frame Noise, white and black levels; no camera table)

Noise model (Frame Noise, `field/framenoise.py`): per plane, var = a m + b_p.

- b_p is the read variance of the frame's own optical-black strip (`rawfeat_cpp.ob_variances`).
- a is the frame's Frame Noise slope, measured with the AF window plus 64 px excluded.
- When a frame's own a fails `own_ok`, a is the median own a of its burst at the same ISO, else a / ISO times ISO.

Inputs:

- **sn_pred** (proto `blackstrip-ln.py` measure()): the runtime's own chain on a synthetic flat mosaic of the box window:
  1. Each plane is filled at the box's per-plane median signal plus Gaussian noise of variance a m_p + b_p.
  2. The mosaic goes through crxfast_shrink_hf (the RAW Box shrink, the frame's a and b), rawcrop.luma, tone_m and the
     sharplib noise_sigma.
  3. Because tone_m maps the median to 0.18, sn_pred is the noise at mid grey of this box, in rb_sn's 8-bit units.
  - Closed form (derived): sn ~= 54.9 sigma_lin / y_med. The simulation is 0.70 to 0.75 of the closed form without the
    shrink and demosaic factor; checked on the burst.
- **sn_ref**: the same quantity for a box at a fixed reference signal, sn_ref = K sqrt(a m_ref + b_G) / m_ref, with
  m_ref = f_ref (white - black_G).
  - f_ref = 0.08262 is the median m_G / (white - black_G) over the 1285 pair-crop frames.
  - K = 30.33 is the median sn_pred / srel_G over the same frames, the tone-unit calibration.
  - The fit uses only the sensor's state. It is flat inside a burst by construction and keeps the ISO, gain and aperture
    gain that b and a carry.

Medians per ISO over 1982 pair-crop and validation AF-box frames (R5 Mark II mostly):

| ISO | n | rb_sn | sn_pred | sn_ref |
|---|---|---|---|---|
| 100 | 34 | 0.68 | 0.66 | 0.51 |
| 400 | 29 | 1.30 | 1.26 | 0.97 |
| 1000 | 18 | 3.17 | 2.89 | 1.35 |
| 1600 | 38 | 2.51 | 2.25 | 1.86 |
| 2500 | 127 | 3.09 | 2.31 | 2.35 |
| 5000 | 59 | 4.77 | 4.76 | 3.34 |
| 6400 | 262 | 4.22 | 3.74 | 3.80 |
| 8000 | 80 | 6.68 | 5.84 | 4.28 |
| 12800 | 360 | 9.42 | 8.91 | 5.51 |
| 25600 | 219 | 8.66 | 8.77 | 8.47 |
| 51200 | 99 | 13.17 | 13.78 | 12.90 |

- rb_sn and sn_pred are non-monotone in ISO: the content of each shoot leaks in, for example ISO 1000 against 1600, and
  8000 or 12800 against 25600.
- sn_ref is monotone, with a log-log slope of about 0.5 (shot-limited).

Within-burst sd of Ln (median over bursts):

| input | pair crops H / C / P / R | AF boxes C / P / R | R AF-box bursts with sd > 0.25 |
|---|---|---|---|
| rb_sn | 0.022 / 0.001 / 0.056 / 0.021 | 0.006 / 0.130 / 0.034 | 6 of 43 |
| sn_pred | 0.010 / 0.000 / 0.022 / 0.009 | 0.002 / 0.063 / 0.028 | 8 of 39 |
| sn_ref | 0.004 / 0.002 / 0.002 / 0.003 | 0.002 / 0.003 / 0.003 | 0 of 39 |

The registered pair crops hardly move Ln. The harness on crops therefore cannot see the AF-box effect, so section 4 also
scores every frame on its AF box.

## 4. Harness results (`analysis-scripts/pairval/validate.py` read rules and bootstrap; burst unit, 2000 draws)

Arms:

- V0 rb_sn: merged12b as shipped.
- V1 sn_pred.
- V2: the burst median of rb_sn.
- V3: the burst median of sn_pred.
- V4: sn_ref.
- V5: no noise, Ln 0.

Each arm is run with no refit, or with a stage-B refit:

- The refit is least squares of u on [1, Ln, C, med z_tile75, med z_x_E] over the R frames with a pair-fit u (se < 1),
  with stage A as shipped.
- R pairs are scored with the coefficients refitted without their own burst.
- H, C and P are not stage-B rows.

The recomputation reproduces the cached logit_crop exactly (max |d| 0 over 1285 frames). V1, V3 and V4 lose about 90
pairs (frames with no a of their own and none at the same ISO in the burst). All differences below are paired against V0
on the pairs both arms order.

**Judged crops**, agreement % [95 % CI], paired vs V0:

| group | V0 | V1 no refit | V2 | V3 | V4 no refit | V4 B refit | V5 no refit |
|---|---|---|---|---|---|---|---|
| H (1108) | 93.2 | +0.0 | +0.0 | +0.0 | +0.2 [+0.0, +0.6] | +0.2 | -1.0 [-1.9, +0.0] |
| C (324) | 92.9 | -0.3 | +0.0 | -0.3 | +0.0 | +0.3 [+0.0, +1.1] | -0.3 |
| P (47) | 97.9 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 |
| R (903) | 74.8 | +0.4 [-0.1, +0.9] | +0.0 | +0.2 | -0.4 [-1.3, +0.7] | -0.2 | -0.4 |
| ISO < 1600 (262) | 88.5 | +0.0 | +0.0 | +0.0 | -0.5 [-1.6, +0.0] | -0.5 | -0.8 |
| ISO 1600-5000 (562) | 82.4 | +0.2 | +0.0 | -0.2 | -0.7 [-1.7, +0.2] | -0.6 | -0.5 |
| ISO >= 6400 (1558) | 87.3 | +0.1 | +0.0 | +0.1 | +0.3 [-0.2, +0.9] | +0.3 | -0.7 |
| all (2382) | 86.3 [83.0, 89.2] | +0.1 [-0.1, +0.3] | +0.0 [-0.2, +0.2] | +0.0 | -0.0 [-0.4, +0.4] | +0.0 [-0.4, +0.5] | -0.7 [-1.3, +0.0] |

**AF box** (each frame scored on its camera AF box in its burst, merged12b inputs from track.measure, no Green Detail or
Band Ladder, no refit; owner picks made on the crops):

| group | V0 | V1 | V2 | V3 | V4 | V5 |
|---|---|---|---|---|---|---|
| C (324) | 87.4 | -0.3 | -0.3 | -0.3 | -0.3 | -3.5 [-7.5, +0.0] |
| P (47) | 53.2 | +0.0 | -2.1 | -2.2 | +0.0 | -2.1 |
| R (903) | 65.4 | +1.5 [+0.2, +3.1] | +0.4 | +0.5 | +0.6 [-1.3, +2.4] | -1.1 |
| ISO < 1600 | 78.9 | +0.5 | +0.4 | +0.5 | +0.5 [+0.0, +1.5] | +2.3 [+0.9, +3.9] |
| ISO 1600-5000 | 73.1 | +0.7 | +0.4 | -0.4 | +1.3 [-0.4, +3.4] | +0.7 |
| ISO >= 6400 | 62.6 | +1.6 [-0.5, +4.1] | -0.2 | +0.7 | -0.9 [-3.8, +1.3] | -7.2 [-14.7, -0.5] |
| all (1274) | 70.5 [65.2, 75.9] | +1.0 [+0.0, +2.2] | +0.2 | +0.2 | +0.3 [-1.0, +1.6] | -1.7 [-4.4, +0.7] |
| R bursts with AF-box Ln sd > 0.25 (6, 153 pairs) | 67.3 | +0.7 | -0.7 | -1.3 | +0.0 | +2.6 [+1.0, +5.3] |

Stage B on its own target (283 R frames, 265 for V1, V3 and V4; LOBO Spearman of û against the pair-fit u):

| input | b0 | b_Ln | b_C | b_zt | b_zx | s | Spearman LOBO |
|---|---|---|---|---|---|---|---|
| V0 rb_sn | +1.471 | +0.335 | -0.260 | -0.267 | -0.388 | 0.739 | 0.661 |
| V1 sn_pred | +1.433 | +0.331 | -0.272 | -0.222 | -0.390 | 0.748 | 0.659 |
| V2 med rb_sn | +1.477 | +0.324 | -0.259 | -0.261 | -0.390 | 0.741 | 0.661 |
| V4 sn_ref | +1.412 | +0.457 | -0.277 | -0.201 | -0.338 | 0.754 | 0.658 |
| V5 no noise | +1.647 | 0 | -0.268 | -0.091 | -0.389 | 0.766 | 0.618 |

**Level shares**, validation-set AF boxes (no labels; option B, no airy floor; 697 frames, 666 for V1, V3 and V4), sharp
/ likely / soft / very soft %. These are AF-box inputs without Green Detail or Band Ladder (`valset/afbox3.json`), so V0
here is not the 14.5 / 37.7 / 29.1 / 18.7 of the viewer run with the burst terms:

| arm | all | ISO >= 6400 |
|---|---|---|
| V0 (merged12b) | 21.7 / 49.2 / 25.8 / 3.3 | 9.2 / 53.1 / 32.1 / 5.6 |
| V1 no refit | 22.2 / 53.8 / 20.6 / 3.5 | 9.8 / 54.8 / 29.8 / 5.6 |
| V4 no refit | 21.3 / 64.6 / 12.3 / 1.8 | 9.2 / 72.1 / 16.7 / 2.0 |
| V4 B refit | 19.5 / 59.5 / 20.3 / 0.8 | 6.9 / 58.0 / 33.8 / 1.3 |
| V5 no refit | 30.7 / 60.5 / 7.7 / 1.0 | 32.1 / 58.4 / 9.2 / 0.3 |
| V5 B refit | 8.0 / 74.5 / 17.1 / 0.4 | 11.8 / 73.4 / 14.4 / 0.3 |

Reading:

- The noise prior (b_Ln) and the Ln interactions carry the between-burst level: without them the LOBO Spearman falls from
  0.661 to 0.618, and high-ISO frames move to sharp (9.2 to 32.1 %).
- The variation inside a burst adds nothing that the pairs see.
- On V4's scale the shipped s0, lo and hi do not fit: sn_ref is clipped at lo for most frames below ISO 1000, and the
  refit's b_Ln is 0.457. The shares need the refit and their own s0, lo and hi.

## 5. Recommendation

1. **Replace** Ln's input by sn_ref (Frame Noise at a reference exposure: the frame's own Dark Strip b and noise slope a,
   tone-calibrated):
   - Ln = log2(sn_ref / s0_ref), with s0_ref, lo_ref and hi_ref taken again from the fit rows.
   - It is content-independent, flat inside a burst, and monotone in ISO.
   - It costs one sqrt per frame (a and b are already measured in the RAW step).
2. **Refit** stage B on it (b_Ln about 0.46 on the R rows), together with the stack refit the owner has now asked for.
   Pair agreement says the stage-A weights can stay.
3. **Do not drop** the noise term: -0.7 [-1.3, +0.0] on crops, -7.2 [-14.7, -0.5] on the AF box at ISO >= 6400, and a
   Spearman loss of 0.04.
4. **Alternative if the owner wants the box's own SNR:** sn_pred, the noise of this box at its own exposure. It is
   texture-free but still moves when the AF box moves, as the physics does. It is the only arm with a CI touching > 0 on
   the AF box (+1.0 [+0.0, +2.2]; R +1.5 [+0.2, +3.1]). It does not answer the owner's complaint (R52_9502 keeps Ln 1.59).
5. **Kill rule** for the replacement on the owner's validation pairs, against merged12b on the same pairs: a paired 95 %
   CI entirely below 0 in any set or ISO band.

Derived: the tone-slope argument and the closed form. Checked numerically: rb_sn re-measured equals the cached values
(median ratio 1.000 on 93 of 112 bursts; 0.68 to 1.13 on 19 bursts, most of them C, P and R bursts of 5 to 12 frames, where the frame's own a failed and the runtime took a folder pool a while the prototype pools over the burst; V0 always uses the cached values);
sn_pred against rb_sn on the burst. Cited: the sharplib kernel and the runtime modules named above. Guess: none of the
numbers. The g_B blue-gain excess (KNOWLEDGE 4) is ignored in sn_pred, because one a is used for every plane.
