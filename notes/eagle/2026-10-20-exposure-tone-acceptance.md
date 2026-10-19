# Exposure Tone RAW Box below ISO 1600: acceptance test (eagle, 2026-10-20)

Brief (magpie): run the acceptance test defined in `2026-10-20-jpeg-vs-raw-low-iso.md` (section 6) before anything is built.
The Exposure Tone (N_EXP 1.10, C_EXP 0.1058, TOP 275) is applied to the shipped shrunk decode below ISO 1600. The test is
merged14's harness, held out by scene, with stage A and stage B refit, plus V and the low-ISO card sweeps.

Labels:
- The pair picks are the owner's (**human**).
- The stage-B target (the R pair-fit u) and the cross-stack u_geo are **human-derived**.
- The sweep target u is **agent-derived** geometry.
- Level shares carry no labels.

## Verdict: killed (rules 2 and 3 fail)

| rule | measured (fit sets below ISO 1600 unless stated) | bar | result |
|---|---|---|---|
| 1 Exposure Tone minus JPEG box | -1.1 [-3.7, +1.2] (262 pairs) | CI not entirely below 0, point >= -1.5 | pass |
| 2 Exposure Tone minus shipped RAW Box | +1.1 [-0.8, +2.9] | point >= +1.5 | **FAIL** |
| 3 V below ISO 1600, Exposure Tone minus JPEG box | -6.1 [-16.7, +2.4] (49 pairs) | not worse than -3 | **FAIL** |
| 4 sweeps below ISO 1600, Spearman minus shrink | +0.004 [+0.001, +0.008] (17 sweeps) | not below -0.01 | pass |

The JPEG box stays as merged14 has it. The frozen-model gain of the first note (+3.7 against the shipped box) shrank to +1.1
once stage A and stage B were refit held out. On V, the only set never fitted, the Exposure Tone recovers half of the JPEG's
lead: shrink 61.2, Exposure Tone 67.3, JPEG 73.5. The tone mechanism stands, but this tone does not reproduce the JPEG's
advantage well enough to replace it.

Recommended now: keep the JPEG box below ISO 1600 and add the geometry fallback. When `DistortionCorrectionSetting` is On,
read the RAW Box, because the JPEG content moves up to 55 px at 28 mm. That fallback costs nothing on the owner's files: no
frame of the owner's own shooting has distortion correction On.

## Reproduction check

The harness reproduces merged14's own low-ISO numbers:
- JPEG box minus shrink below ISO 1600: +2.3 [-0.5, +5.0] (design note: +2.3 [-0.8, +5.5]).
- V below 1600: +12.2 (note: +12.2).
- Sweeps below 1600: 0.933 (note: 0.929).

All box inputs (shrink, JPEG, Exposure Tone) are measured by one library call on one region. The runtime's own values match
to 1e-4 for fa_p and fa_tile75.

`track.measure` returns the JPEG's `es_n50` below ISO 1600 since merged14. A RAW-only arm built from the runtime's measure
output therefore carries a JPEG input; this run measured `es_n50` from the RAW grey instead.

## Full table (held out, burst bootstrap; paired on the same pairs)

| group | shrink | JPEG box | Exposure Tone | E.T., MAIN z-map | E.T. at every ISO |
|---|---|---|---|---|---|
| all fit sets (2381 pairs) | 80.2 | 80.2 | 80.3 | 80.4 | 79.9 |
| ISO < 1600 fit sets | 85.1 | 87.4 (+2.3) | 86.3 (+1.1) | 87.0 (+1.9 [-0.4, +4.1]) | 85.1 (+0.0) |
| R ISO < 1600 | 78.8 | 83.2 | 81.0 | 82.5 | 80.3 |
| C ISO < 1600 | 92.0 | 92.0 | 92.0 | 92.0 | 91.2 |
| V ISO < 1600 (49) | 61.2 | 73.5 | 67.3 | 69.4 | 69.4 |
| ISO 1600-3200 | 87.3 | 86.7 | 87.3 | 87.9 | 87.0 (-0.3) |
| ISO 3201-6399 | 72.6 | 72.1 | 71.2 | 68.4 | **68.4 (-4.2 [-7.0, -1.1])** |
| ISO >= 6400 | 78.8 | 78.6 | 79.0 | 79.3 | 79.0 (+0.2) |
| cross-stack, all ISO (26 stacks, human-derived u) | 81.2 | 80.7 | 82.0 | 80.7 | 80.9 |
| sweeps < 1600, Spearman (agent-derived u) | 0.933 | 0.936 | 0.937 | 0.940 | 0.941 |

- **The MAIN z-map arm** reads the same Exposure Tone values against the RAW Box's mean and sd instead of J5's.
  - It was a sensitivity check, not the pre-registered arm.
  - It does better: +1.9 against shrink, -0.4 against the JPEG.
  - It still fails rule 3: V is -4.1 against the JPEG.
  - It must not be adopted on this evidence, because choosing it now would be a decision made after seeing the results.
- **ISO 1600 and above:** the Exposure Tone at every ISO costs 4.2 [-7.0, -1.1] points at ISO 3201-6399 and is flat
  elsewhere. Do not extend it above ISO 1600.

## Level shares, no labels

These were asked for in case the test passed; they are given for the record. merged14 is the shipped model; merged15 is the
refit Exposure Tone arm (sharp / likely / soft / very soft %).

| frames below ISO 1600 | n | merged14 | merged15 (E.T., refit) |
|---|---|---|---|
| park1 camera AF boxes | 712 | 29.1 / 20.1 / 16.9 / 34.0 | 24.6 / 21.5 / 19.2 / 34.7 |
| park30sep camera AF boxes | 280 | 45.7 / 20.0 / 11.4 / 22.9 | 36.8 / 25.7 / 15.0 / 22.5 |
| validation camera AF boxes | 178 | 35.4 / 20.8 / 18.5 / 25.3 | 23.6 / 30.9 / 25.3 / 20.2 |
| R judged crops | 66 | 36.4 / 33.3 / 16.7 / 13.6 | 30.3 / 33.3 / 22.7 / 13.6 |
| V judged crops | 64 | 45.3 / 26.6 / 9.4 / 18.8 | 39.1 / 31.2 / 17.2 / 12.5 |

The Exposure Tone arm moves 5 to 12 % of low-ISO frames from sharp to likely or soft.

Constants of the killed arm (all rows), for the record:
- STAGE_A (merged14 term order) = 0.3546, 0.7518, -0.0454, -0.3401, -0.1342, -0.0175, 3.5843, -1.8462, 2.8421, -0.7386,
  2.8676, -0.0886.
- STAGE_B = 1.3369, 0.5872, -0.3788, -0.3700, -0.2723.
- K_SLOPE 2.5442 (LOBO sd 0.7129).
- Inputs read against J5's mean and sd.

## Prototypes (PROTOTYPE, not runtime code)

- `notes/eagle/proto/2026-10-20-et-score.py` scores the pair crops and the card sweeps in the m14 cache format with three box
  inputs (shrink, JPEG, Exposure Tone) measured the same way.
- `notes/eagle/proto/2026-10-20-et-afbox.py` gives the Exposure Tone readings of the camera AF boxes of the park and
  validation frame tables.
- `notes/eagle/proto/2026-10-20-et-eval.py` runs the arms and the held-out tables, the cross-stack and sweeps checks, the
  kill rules, the constants and the level shares.

Rerun (scratch cleaned):
1. Build the sweep set with `2026-10-19-m14-sweeps.py` on the card stack tables.
2. Run `et-score.py` over the sweeps and the sets H, C, P, R, V1, V2 with the scoped roots (about 50 min on two cores).
3. Run `et-afbox.py` on the eagle-roi af_field tables (about 10 min).
4. Run `et-eval.py`.
