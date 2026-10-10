# RAW-only readings at very high noise (spike, no verdict)

Question: at very high noise (burst 660 of the 2026-10-10 card, ISO 20000 / 25600), should the JPEG edge test (No-Edge Rule on
`fa_tile75`) and the JPEG inputs be dropped, with the level taken from RAW readings alone (`lum_r2post`, `lum_z2_log10`, `x_E`)?
Labels: HUMAN only (the user's four grades on the 854 set; the user's picks in spot 9, round 7, round 6). No agent labels anywhere.
Code (throwaway): `analysis-scripts/rawnoise/rawonly/` (`m1_models.py`, `m2_checks.py`, `m3_v2.py`, `explore.py`). Raw outputs and the
contact sheet are in scratch (`magpie-data/_scratch/rawonly/`: `m1_models.txt`, `m2_checks.txt`, `v2.csv`, `sheet/burst660_zones.png`).

## 1. Burst 660 (R52_1931-1941, 11 frames, Eye AF on a person, the eye is in the zone)

Cause of the noedge level: the JPEG `fa_tiles` is 0 in 10 of 11 frames (no tile passes the noise test of the JPEG edge measure at
fa_sn 7.6-9.0), so `fa_tile75` is NaN and `merged.no_edge` fires before the model runs. Only 1931 has one tile (tile75 0.198) and scores
(p 0.259, unsure). The Noise Gate is on for all 11 (fa_sn far above 2.3). The 854 set tops out at fa_sn 9.48 but only 5 rows are at
fa_sn >= 7 (2 bursts), so merged9 never saw this noise; Ln is clipped at fa_sn 6.64.

Frame: ISO, fa_sn, tile75, level, r2post, z2, x_E (state, se), RAW v2 state (zREF, zB2), R3 p, R2 p, user grade

- 1931: 25600, 8.98, 0.198, unsure p 0.259, -0.72, +0.09, -0.74 (edge, 0.57), nodetail (2.2, -0.7), 0.20, 0.29
- 1932: 25600, 8.29, nan, noedge, -1.66, -0.52 (floor), -0.19 (edge, 1.18), lowsnr (3.9, 0.3), 0.003, 0.002, user sharp (spot 9)
- 1933: 25600, 8.31, nan, noedge, -1.45, -0.52 (floor), +1.32 (edge, 0.03 = s floor), nodetail (2.2, 0.2), 0.02, 0.005
- 1934: 25600, 7.61, nan, noedge, -0.26, +0.40, +1.32 (floor), nodetail (1.9, 1.0), 0.92, 0.87
- 1935: 20000, 7.88, nan, noedge, -0.33, +0.20, +1.21 (edge, 0.16), nodetail (-0.6, 0.5), 0.87, 0.79
- 1936: 20000, 8.82, nan, noedge, -1.24, -0.26, -0.36 (edge, 0.99), nodetail (2.7, -1.0), 0.02, 0.02, user mid (spot 9)
- 1937: 20000, 8.87, nan, noedge, -0.47, +0.34, +1.32 (floor), lowsnr (3.1, 0.7), 0.81, 0.66
- 1938: 25600, 8.48, nan, noedge, -0.24, +0.78, +1.32 (floor), lowsnr (6.5, -0.1), 0.95, 0.91
- 1939: 20000, 8.80, nan, noedge, +0.07, +1.95, +1.32 (floor), detail (31, 13), 0.996, 0.993
- 1940: 20000, 8.42, nan, noedge, +0.00, +1.63, +1.32 (floor), detail (16, 6.5), 0.99, 0.99
- 1941: 20000, 8.68, nan, noedge, -0.02, +0.91, +1.32 (floor), detail (6.2, 3.1), 0.98, 0.97

R3 / R2 = RAW-only fits (below), p from the merged form. Contact sheet of the 11 zones (looked at): 1939-1941 show a clear eye with
catchlights; 1931-1938 are soft (1932 and 1936 clearly so, yet the user graded them sharp and mid in spot 9). Reading: seven of the
ten noedge frames sit at the x_E floor (1.318, se 0.03), a reading that noise can produce, and the lum_z2 floor appears only on
1932 and 1933. R3 calls 1934, 1935, 1937, 1938 sharp where the sheet shows soft zones, so RAW-only p is not safe in this burst
either; the v2 state separates 1939-1941 (detail) from the rest cleanly.

## 2. Readings by ISO band, card frames4 subset (861 frames, no grades)

By ISO (n, noedge share, fa_sn median, z2 median, x_E at floor share): 8000: 111, 7 %, 4.41, +1.52, 21 %; 10000: 128, 16 %, 5.32, +1.02,
26 %; 12800: 108, 15 %, 6.23, +0.81, 24 %; 16000: 96, 16 %, 5.58, +0.97, 32 %; 20000: 83, 23 %, 6.86, +0.93, 20 %; 25600: 72, 35 %,
6.01, +0.75, 11 %. r2post median rises from -0.67 (below ISO 8000) to -0.55 at 20000-25600; z2 median falls (+1.96 to +0.75), z2 at
the floor stays 0-7 %. x_E is state edge for 93-97 % of the frames at ISO >= 12800 (state none about 1-3 %, lowsnr 0 %), so the x_E state
barely discriminates at these noise levels.

By fa_sn, noedge share: 0-3: 4 %; 3-4: 7 %; 4-5: 10 %; 5-6: 16 %; 6-7: 17 %; >= 7: 34 % (28 of 82 frames). By shipped level (frames at
ISO >= 12800): sharp 149 (r2post median -0.37, z2 +1.25, x_E floor 40 %), likely 73, unsure 16, soft 46 (r2post -1.37, z2 +0.22),
noedge 70 (fa_sn 6.72, r2post -0.46, z2 +0.32, x_E floor 19 %). The noedge frames look in RAW like a mix of sharp and soft ones.

## 3. Models, leave one burst out, 835 usable rows of the 854 set (human grades, target sharp, 47 bursts)

Forms (merged form, lambda 5, ISO >= 1600 rows): M9 (fa_p, tile75, r2post, z2, x_E, refit per fold), R3 (r2post, z2, x_E), R2 (r2post,
z2), H3_T / H2_T (R3 / R2 where fa_sn >= T, else M9), Z_T (M9 with the two JPEG inputs missing where fa_sn >= T, weights not refit).
AUC with 95 % burst-bootstrap CI (1000), paired difference vs M9 in brackets. Level BA = balanced accuracy of the four levels, shipped cuts.

- All 835 (n 835): M9 0.909 [0.878, 0.937]; R3 0.876, diff -0.033 [-0.083, +0.003]; R2 0.872, -0.036 [-0.092, +0.003]; H3_6 0.910, +0.002
  [0.000, +0.004]; Level BA M9 0.539, R3 0.458.
- Ln tertile 1 (fa_sn < 2.76, n 278, 25 bursts): M9 0.949; R3 0.882, -0.066 [-0.145, -0.009]; R2 0.874, -0.075 [-0.156, -0.013] (RAW-only loses).
- Tertile 2 (2.76-3.70, n 278): M9 0.895; R3 -0.018 [-0.040, +0.007]; R2 -0.012 [-0.037, +0.022].
- Tertile 3 (>= 3.70, n 279, 26 bursts): M9 0.858 [0.804, 0.920]; R3 -0.010 [-0.070, +0.029]; R2 -0.016 [-0.086, +0.026]; H3_6 +0.007
  [0.000, +0.018]; Z_5 +0.012 [-0.013, +0.039].
- ISO >= 6400 (n 184, 12 bursts): M9 0.885 [0.822, 0.952]; R3 0.900, +0.015 [-0.026, +0.060]; R2 +0.009 [-0.035, +0.052]; Z_5 +0.019
  [-0.007, +0.048]; Z_6 +0.012 [0.000, +0.033]; H3_6 +0.008 [0.000, +0.023]. Level BA M9 0.505, R3 0.549.
- ISO >= 12800 (n 28, 3 bursts, CIs degenerate): M9 0.929; R3 -0.010; R2 -0.015. No 854 row has ISO above 12800.
- fa_sn >= 5 (n 78, 13 bursts): M9 0.891 [0.779, 0.980]; R3 +0.004 [-0.113, +0.087]; H3_6 +0.022 [0.000, +0.073]; Z_6 +0.023.
- fa_sn >= 6 (n 20, 4 bursts): M9 0.891; R3 and R2 0.984, +0.094 [0.000, +0.182]; Level BA 0.806 to 0.889. fa_sn >= 7: 5 rows, all
  sharp, no AUC.
- Threshold scan: T 5, 6, 7 (fa_sn). Dropping the JPEG inputs above 6 costs nothing overall (+0.002 [0.000, +0.006]) and gains a little
  in the top bands; T 7 changes almost nothing (only 5 rows). The scan rows are in `m1_models.txt`.

Reading: RAW-only is clearly worse at low noise, about equal inside the CI above fa_sn 3.7, and nominally better only where the 854
set has few rows (fa_sn >= 6: 20 rows, 4 bursts). The 854 set cannot test the noise of burst 660: nothing above ISO 12800, 5 rows above
fa_sn 7, and none of its rows is noedge (so the No-Edge Rule itself cannot be tested there). Bootstrap percentile CIs with 3-4 bursts
do not always contain the point estimate.

## 4. Human-label checks (models fitted on the 854 set only, scored out of sample; class cuts 0.31 / 0.78)

Spot 9 (24 graded: soft 5, mid 11, sharp 8; all noedge, Eye AF on people; ISO >= 12800: 15 frames: 3 / 6 / 6): R3 AUC sharp-vs-rest
0.609 (all), 0.481 (ISO >= 12800); R2 0.586 and 0.481. Mean R3 p soft/mid/sharp 0.52 / 0.32 / 0.58: RAW-only does not separate the
spot 9 grades, mid frames included. (Spot 9 contains 1932 and 1936 of burst 660.)

Round 7 (103 graded: soft 47, mid 22, sharp 34; noedge 47 = soft 43, mid 3, sharp 1; scored 56 = soft 4, mid 19, sharp 33):
- All 103: R3 AUC 0.857; R2 0.838 (shipped merged9 has no p on the 47 noedge frames; on its 56 scored frames 0.810).
- ISO >= 12800 (74): R3 0.901; R2 0.859. Scored only, ISO >= 12800 (33): merged9 0.835, R3 0.908, R2 0.824.
- Scored only, fa_sn >= 5 (15): merged9 0.857, R3 0.821, R2 0.768. All scored (56): merged9 0.810, R3 0.769, R2 0.763.
- Noedge 47: R3 puts 38 of 43 soft below 0.31 (AUC 0.826 but only 1 sharp, 3 mid).
Round 6 (ge6400 stratum, 78 picked items, indirect rank pseudo-label of which reading looks right): agreement with the label side:
ungated 66/78 (0.85), jpeg 60 (0.77), gated 63 (0.81), RAW-only R2 65 (0.83). Indirect, rank based; no x_E available for the pool.

## 5. RAW no-detail test candidates

A candidate "passes" when it finds detail; the wanted behaviour is to fail soft frames and pass mid / sharp ones.
- Round 7 noedge (43 soft, 3 mid, 1 sharp): x_E state edge passes 28 of 43 soft (and 3/3 mid, 1/1 sharp); x_E not at the floor 37/43 soft;
  edge with se <= 0.35 28/43 soft; z2 above the floor 25/43 soft; v2 detail 0/43 soft and 1/1 sharp (mid 0/3); v2 not nodetail 6/43
  soft, 2/3 mid, 1/1 sharp.
- Spot 9, all 24 (soft 5, mid 11, sharp 8): x_E edge 4/5 soft, 7/11 mid, 8/8 sharp; x_E not floor 2/5, 5/11, 6/8; edge se <= 0.35 2/5, 6/11,
  4/8; z2 above floor 4/5, 8/11, 6/8; v2 detail 0/5, 0/11, 1/8; v2 not nodetail 2/5, 5/11, 5/8.
- Spot 9, ISO >= 12800 (3 / 6 / 6): x_E edge 2/3, 4/6, 6/6; v2 not nodetail 1/3, 2/6, 4/6; v2 detail 0, 0, 1.
- Reading: the x_E state and the z2 floor pass nearly every frame at this noise (state edge is 93-97 % of frames); they do not reject
  soft round-7 frames well. v2 `detail` rejects soft frames cleanly but also rejects almost every mid / sharp frame of spot 9 (it found
  detail on 1 of 8 sharp); v2 `not nodetail` is the more balanced candidate (round 7: soft 6/43 pass, mid 2/3, sharp 1/1; spot 9: soft
  2/5, mid 5/11, sharp 5/8) but with n this small no threshold is supported. Burst 660 v2 states: detail on 1939-1941 (the clearly sharp
  frames of the sheet), lowsnr on 1932, 1937, 1938, nodetail on the rest.

## Choices not fixed by the brief, and unverified items

- R3 / R2 for the label checks are fitted on all 835 rows; the 854 LOBO tables use per-fold fits. The 854 set holds no frame of
  rounds 6-7 or spot 9 (checked by file, not re-verified for every burst).
- The round-7 noedge items take lum_r2post / lum_z2_log10 from the round-6 ungated frames table joined on (file, time); verified equal to
  pool7 X2 / X3 on the scored rows (to about 1e-7). x_E there is the strata value (shrunk).
- Round 6 is an indirect rank label; the R2 reading is ranked against the pool of its ISO band, the other readings as `analyse6`.
- v2 states use each frame's own noise estimate; no pooled calibration.
- The ge6400 ISO band for round 6 reuses `analyse6.score`; its labels depend on the picked reading, so the R2 agreement is not independent.
- No viewer or runtime file changed; no version constant bumped.
