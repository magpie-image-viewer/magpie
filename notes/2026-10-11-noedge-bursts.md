# No-crisp-edge bursts on the 2026-10-10 evening shoot (bursts 251-253)

Agent investigation, read only; nothing here is a human rating. Data: one R5 Mark II card, folder 100EOSR5 (3560 CR3,
one indoor evening event, RF50mm F1.4 at f/1.4, 1/129 s, people, ISO 3200 to 25600). Burst ids are those of
`field/burst.group` on the whole folder (shot counter plus 0.3 s gap): burst 250 = R52_0518-0519, 251 = 0520-0521,
252 = 0522-0523, 253 = 0524-0525. A 141-frame subset (R52_0480-0620) was analysed in a scratch viewer, and every
fourth frame of the card (861 frames) for the share by ISO.

## The bursts

- Each burst has two frames. Eye AF on a person (Flexible Zone AF 2, AI Servo, subject People), AF box 290-304 px wide
  (3.5 % of the 8192 px width) on a closed or half-closed eyelid and skin; hugging scene, strong magenta light.
- 250 (ISO 8000): 0518 noedge, 0519 noedge. 251 (ISO 8000): 0520 soft, 0521 noedge. 252 (ISO 6400): both noedge.
  253 (ISO 6400): both noedge. So 7 of 8 frames of 250-253 are noedge, not only 251-253.
- Why: `fa_tiles` is 0 (the C++ library found no tile with an edge in the box; `fa_hf` 0.33-0.65, `fa_sn` 4.2-4.9 = noisy),
  so `fa_tile75` is NaN and `merged.no_edge` (the No-Edge Rule, since merged4, commit 76f64cc) returns True before
  the model runs (`field/rawgate.py` score_frames, `field/cppmodel.py` lines 232-233). No p, level noedge, `mg_model` empty.
- The Noise Gate is on for all of them (JPEG noise >= 2.16), so the RAW Detail pair (`lum_r2post`, `lum_z2_log10`) and
  RAW Edge Width are computed and stored (state `edge`, x_E, s_hat 0.40-2.00 px, se 0.03-1.58, core 340-1157 px of the
  box) but never reach a p.

## Mechanisms and why none set a level

- JPEG tiles (C++ library, Merged Fusion input): no tile qualifies, so the rule fires. The box is smooth skin and a lid.
- RAW Detail v1 (lum_r2post, lum_z2): computed, not used: the No-Edge Rule is decided on the JPEG tile alone.
- RAW Edge Width: reads `edge` on all 8 frames, with a small core and large se (median se on the noedge frames 0.56
  against 0.20 on the others, median core 630 against 8634 px). Not used for the same reason.
- Subject mode (T, Auto Seed): not run until the user selects a subject. Run here on 250-253 (Auto Seed pick: the person,
  mask under the AF box): the Subject Tiles zone (480 px) falls on hair at the forehead, in the same plane within the
  depth of field, and is scored by the Fusion Score: 0518 sharp 0.98, 0519 soft 0.006, 0520 soft 0.017, 0521 likely 0.46,
  0522 sharp 0.95, 0523 sharp 0.99, 0524 sharp 0.99, 0525 sharp 0.98. The contact sheet shows visible hair strands in
  0522-0525.
- Library View readings (lib_*): lib_tiles_c 0-2 of 1-4 tiles, lib_p_tex 0-0.07: nothing crisp either. No level from it.

## Verdict

- (a) for the AF box, mostly: it covers a closed eyelid and skin at ISO 6400-8000 with no edge. The rule is correct there.
- (b) in part: the rule keys on the JPEG tile only, so a frame whose box has no JPEG tile gets no use of the RAW pair that
  exists. With the rule bypassed (JPEG inputs at the median, RAW pair and x_E real) the p of the seven noedge frames is
  0.003-0.89 (0522 0.76, 0524 0.89, 0523 0.12, 0525 0.49, the others under 0.03). That is a wide, uncalibrated spread
  (median-filled JPEG inputs, large se); not shown to be better than noedge. Not tested against labels.
- (c) not a regression: the same frames (R52_0516-0529) at the commit before merged9 (8205177) give the same noedge
  on 0518, 0519, 0521-0525.
- The level that does read them is Subject mode, which needs T (Auto Seed off by default).

## Share of noedge by ISO (every fourth frame of the card, 861 frames; levels of the current main)

- under ISO 3200: 5 of 42 (11.9 %); 3200-6399: 4 of 159 (2.5 %); 6400-12799: 28 of 301 (9.3 %); 12800 and above:
  70 of 359 (19.5 %); ISO 25600 alone 33 % (n 72). All frames 107 of 861 (12.4 %).
- Noedge boxes are smaller (median 270 px against 426 px) and noisier (median fa_sn 5.9 against 4.5).
- Among the 107: 94 have a RAW Edge Width reading (state edge), 6 state none, 7 no RAW features (Noise Gate off, ISO
  below the anchor).

## Unverified

- No ground truth for these frames: whether the eyelid is in focus is not known; the sharp subject levels read hair.
- Burst ids assume the whole folder was opened; a viewer opened on a part of the card numbers them differently.
- Share by ISO is from every fourth frame, not all 3560.
