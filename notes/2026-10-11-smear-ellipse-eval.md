# Smear Ellipse evaluation (spike, 2026-10-11)

Env for the scripts: SMEAR, MFUSE, RAWS_* (see `extract.py`). Protocol: section 9 of `notes/eagle/2026-10-11-motion-reading-design.md`, eagle's prototype constants unchanged. Labels are the user's human grades and Motion tags (scratch copy from the motionfuse join). No agent labels used. Throwaway code: `analysis-scripts/rawnoise/smear/`. Burst bootstrap, 2000 resamples, 95 % CI.

## Result: kill at step 2 (and step 1 as written)

### Step 1: static null (stack0929, 388 frames, 8 JPEG read errors)
- As written (eagle's reading, all identified frames): false motion at z = 6 is 17.4 % (z up to 2124). Kill: no z* <= 6 reaches 5 %.
- Cause: the stack is heavily defocused, so bins pin at the table ends (0.3 or 16 px) and the jackknife variance sits at its floor (0.01), which gives huge false z.
- Deviation V1 (mine): drop bins at the table ends before the ellipse fit, then require coverage (>= 4 bins over >= 3 of 4 sectors). False motion 0.7 % at z = 4, 2.9 % at z = 3, but only 136 of 380 frames identified.
- Phase correlation of consecutive windows: median shift 0, 44 of 58 pairs 0, peak correlation median 0.97. The stack is static; a few larger shifts (max 42 half px) probably come from defocus content change (unverified).
- z* used: 4 (smallest tested with <= 2 % under V1 is 4; z = 3 also run).

### Step 2: reading quality (1780 labelled frames, 97 Motion tags)
Gated reading L_db (V1 refit, z* = 4), motion-tagged vs graded sharp non-motion, rows with Blur Meter tiles >= 3 (n 1149, 93 motion, 208 bursts):
- Smear 0.586 [0.524, 0.636]; Blur Meter 0.739 [0.611, 0.822]; paired difference -0.153 [-0.226, -0.051].
- Pass needs AUC >= 0.65 and gain >= +0.03: both fail.
- z* = 3: 0.625 [0.550, 0.687], diff -0.113 [-0.198, -0.015]. Still fails.
- As written without V1, z* = 6: 0.538 [0.503, 0.574], diff -0.201.
- Ungated L_db vs sharp: 0.677 [0.581, 0.758]. Gate passes: motion 19.6 %, sharp 2.6 %, soft 4.0 %.
- Median L_db at gate: motion 19.6 px, sharp 8.5, soft 16.7. Identified share: motion 68 %, sharp 46 %, soft 57 %.

### Step 3: fusion (run for the record, leave-one-burst-out, all 1718 frames with p)
Grid m1 in {0..30}, m0 in {4..60, inf}; fitted by in-fold AUC.
- Fitted (full data): z* = 4: m1 = 8, m0 = 30 (LOBO picks (8, 30) in 186 of 212 folds, (8, 20) in 26). z* = 3: m1 = 4, m0 = 60.
- Pooled AUC diff vs merged9 p (z* = 4): +0.002 [-0.001, +0.005] (base 0.893). ISO >= 6400: -0.001 [-0.005, +0.003]. ISO < 1600: +0.006 [-0.011, +0.030]; ISO 1600-5000: +0.002 [0.000, +0.005].
- Sharp vs motion-tagged subset: +0.017 [0.003, 0.043].
- Moved down from sharp/likely (LOBO): 15 frames, 5 motion-tagged, 7 graded sharp, 3 graded slight/soft. Precision 0.533 (pass needs >= 0.6; Blur Meter 0.37). Graded sharp pushed down 7 (Blur Meter 60).
- z* = 3: 18 moved, 5 motion, 10 graded sharp, precision 0.444 (below the 0.5 kill line).
- The change is tiny: the gate passes on 67 frames only (z* = 4). Within-burst pair accuracy -0.001 [-0.002, 0.001]; top-1 unchanged.
- Eagle's x_E variant (from s_major, no new weight) not run separately: step 2 already kills the reading.

### Step 4: burst 705 (2026-10-10 card, read only)
Fitted parameters (z* = 4, m1 = 8, m0 = 30): not fixed. 2154 has L_db 4.57 (z_R 2.32), 2156 has L_db 6.98 (z_R 2.45). Both are below z* and below m1, so neither is penalised; merged9 p stays 0.758 (2154) against 0.903 (2156). 2156 still ranks above 2154. Raw order by L_db would put 2154 first, but the readings are inside the noise (z_R about 2.3 to 2.5).

### Step 5: spot 10
`spot10/round/picks.csv` exists but holds 19 of 31 items (round not finished). Not scored: pending.

### EXIF angular cap vs V_MAX
Lab frames: median focal length 500 mm, median exposure 1/1600 s (5th to 95th percentile 1/1600 to 1/250), pitch about 5.3 um. A cap `omega_max t f / p` matched to V_MAX at 500 mm gives 3000 px/s at 50 mm and 36000 px/s at 600 mm. It is lower than V_MAX for 20 % of the frames. The cap under 3 px is rare (0.7 %), so skipping capped frames would hardly change anything here. omega_max itself was not calibrated from the box-speed steps (not done).

### Cost
Per frame (perf_counter, median, 12 parallel workers so a little inflated): RAW decode of the window 182 ms, ellipse estimate 305 ms. By ISO: < 1600 215 ms, 1600 to 6400 195 ms, >= 6400 851 ms (n 277 / 811 / 664). Burst 705 (ISO 4000 to 12800): decode 329 ms, estimate 1050 ms.

### Unverified
- The V1 deviation is my choice, not eagle's.
- Defocus content change as the cause of the larger stack shifts.
- The cost numbers were taken under parallel load.
