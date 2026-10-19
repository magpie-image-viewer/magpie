# JPEG box vs RAW Box: switch on sn_ref instead of EXIF ISO (eagle, 2026-10-20)

Brief (magpie, for the owner): key the merged14 box-source switch (`merged.JPEG_ISO_MAX = 1600`, `rawgate.jpeg_box(iso)`) on
a noise value instead of EXIF ISO, so that it carries over to other bodies. Pick the quantity, derive the threshold that
reproduces ISO 1600 on the R5 Mark II, test it held out, check other bodies, and give sparrow the constants.

Labels:
- The pair picks are the owner's (**human**).
- The stage-B target (the R pair-fit u) is **human-derived**.
- The sweep target u is **agent-derived** geometry.
- sn_ref, EXIF and the body numbers use no label.

## 1. Answer

- **Quantity:** `sn_ref`, the Reference-Exposure Noise (`rawgate.sn_ref_of`, `row_sn_ref`). It is the value the score
  already reads as Ln.
- **Threshold:** `SN_JPEG_MAX = 1.70` (8-bit units of rb_sn). A frame with a RAW Box takes the JPEG box when
  `sn_ref < 1.70`.
- **Why 1.70:**
  - It is the centre of the range 1.685 to 1.721. Any cut in that range changes the side of 1 frame out of 12,012 R5 Mark II
    frames.
  - ISO 1250 frames reach at most 1.685. ISO 1600 frames start at 1.721.
- **Held out:**
  - The noise cut is identical to the ISO cut on every pair: 0 of 131 pair bursts change side, so the difference is
    +0.0 [+0.0, +0.0] in every set and band.
  - The cut sweep shows 1600-equivalent is at the best place, or within noise of it:
    - Lower cuts lose on V (800-eq -5.6, 1250-eq -1.4).
    - 2000-eq is identical.
    - 3200-eq trades -1.4 at ISO 1600-3200 on the fit sets against +1 V pair.
- **Other bodies:** sn_ref reaches 1.70 at about:
  - ISO 2400-2800 on the R1.
  - ISO 2350 on the R8 (one file).
  - ISO 1100-1350 on the R5, the same class as the R5 Mark II, which crosses near ISO 1360.
  - The RP sample has no noise line. No R6-family file is on the local roots.
- **Fallback:**
  - When sn_ref is missing, keep the ISO rule (`iso < 1600`).
  - It has no effect on the score: a frame without sn_ref is scored by J5 whatever the box source (`merged.which`). Only the
    `box_src` label changes.
- **Versions:** bump `merged.MODEL_V` (proposed `merged14n`). `librows.REACH_V` follows. No weight changes. Details in
  section 6.

## 2. The quantity

`sn_ref = K sqrt(a m + b_G) / m`, with:
- `m = SN_REF_FRAC (white - black_G1)`, a fixed 8.26 % of the clipping level.
- `a`, the frame's Frame Noise slope (the green-pair quincunx residual, KNOWLEDGE 0).
- `b_G`, the G1 Dark Strip variance.
- `K = 30.33`, which puts it in rb_sn's 8-bit units.

Why this one:

| need | sn_ref | alternatives |
|---|---|---|
| available whenever the RAW Box is read | yes: `merged_inputs` already computes it for every row with a RAW Box. Missing means J5, so the switch is moot then. | rb_sn: also there |
| no image content | yes: gain and read noise only, flat inside a burst (CV 0.8-2.4 % per ISO at >= 1600) | rb_sn depends on the box's tone and texture (merged12n note), so it is not a sensor state |
| body-independent meaning | the per-pixel noise relative to a fixed share of the clipping level. White level, black level and bit depth cancel. | ISO: the gain setting, whose noise differs by body. Ln = clip(log2(sn_ref / s0)) is the same value, clipped; no gain. |
| monotonic in ISO on one body | yes (section 3) | |

What it does not capture:
- It is a per-pixel measure, not a per-area one. A 24 MP body reaches the threshold at a higher ISO than a 45 MP body. That
  is the intended reading for a box measured in sensor px.
- It does not see Canon's JPEG processing, which is keyed on ISO. 5aq found that the low-ISO JPEG lead comes from the tone
  (the Scoring Tone on bright crops), not from noise.
  - If that lead belongs to the exposure regime rather than to the noise, ISO (the exposure) would be the more transferable
    key on the low side.
  - R5 Mark II data cannot separate the two, because ISO and sn_ref are one-to-one there.
  - The noise key is the right physical reading for the high side, where the RAW path gains as noise rises. This is
    inferred, not tested on a second body (no other body has pairs).

## 3. sn_ref per ISO on the owner's R5 Mark II frames

Sources:
- Pair-set frames (H, C, P, R, V1, V2, 26 card sweeps) from the et-score cache.
- park1 and park30sep from the af_field tables with the runtime's `rb_sn_ref` (8733 frames, all electronic shutter, C-RAW).

| ISO | n | min | p1 | median | p99 | max | CV % |
|---|---|---|---|---|---|---|---|
| 800 | 104 | 1.118 | 1.119 | 1.293 | 1.525 | 1.526 | 6.2 |
| 1000 | 81 | 1.135 | 1.230 | 1.355 | 1.617 | **1.748** | 6.9 |
| 1250 | 362 | 1.371 | 1.383 | 1.625 | 1.675 | **1.685** | 3.2 |
| 1600 | 823 | **1.721** | 1.753 | 1.853 | 1.956 | 2.028 | 1.8 |
| 2000 | 686 | 1.944 | 1.967 | 2.066 | 2.248 | 2.283 | 1.9 |
| 2500 | 854 | 2.199 | 2.256 | 2.324 | 2.426 | 2.470 | 1.5 |
| 3200 | 765 | 2.521 | 2.541 | 2.630 | 2.751 | 2.852 | 1.8 |

The full table, ISO 100 to 51200, is in the threshold proto's output. Notes on the spread:
- **Below ISO 1600** the spread is 3-7 %, and adjacent ISOs overlap. Own-slope estimates of low-noise frames scatter more.
- **The one outlier** is park30sep R52_1065 (ISO 1000, sn_ref 1.748). Its own slope is a = 3.80, against about 2.3 for its
  ISO. It is the single frame the 1.70 cut moves (JPEG box to RAW Box).
- **From ISO 1600 up** the CV is 1-2.4 %. ISO steps are separated: a 1/3-stop step is about 12 % in sn_ref.
- **Dark Strip read variance** per ISO squared (park tables) drops in steps at ISO 200, 400, 800 and 1600, then stays flat
  (about 55e-6 DN^2 per ISO^2).
  - So ISO 1600 is where the R5 Mark II's read noise becomes constant in electrons (ISO invariance from there on). This is
    inferred from the strip, not from a Canon source.
  - The read noise is 3-10 % of the variance at m_ref, so sn_ref mostly follows sqrt(a).

**Cuts equivalent to "ISO < X".** The per-frame value is the log-centre of the T range that changes the fewest frames. The
burst-median value is the gap centre of the single-ISO burst medians, for reference.

| X | T per frame | frames changed (of 12,012) | T range at that minimum | T burst median |
|---|---|---|---|---|
| 800 | 1.189 | 16 | 1.184-1.194 | 1.223 |
| 1250 | 1.482 | 21 | 1.481-1.483 | 1.549 |
| **1600** | **1.703** | **1** | **1.685-1.721** | 1.739 |
| 2000 | 1.952 | 11 | 1.951-1.953 | 1.995 |
| 3200 | 2.495 | 0 | 2.470-2.520 | 2.514 |

**Frames that change side at T = 1.70.**

| set | frames | per-frame rule | per-burst-median rule |
|---|---|---|---|
| H | 575 | 0 | 0 |
| C | 248 | 0 | 0 |
| P | 46 | 0 | 0 |
| R | 414 | 0 | 2 (ISO 1600, mixed-ISO burst) |
| V1 + V2 | 97 | 0 | 0 |
| card sweeps | 770 | 0 | 0 |
| park1 | 7318 | 0 | 63 (all in mixed-ISO bursts: ISO 1250 8, 1600 49, 2000 2, 2500 4) |
| park30sep | 1415 | 1 (ISO 1000) | 2 (mixed-ISO bursts) |

The per-frame rule is the drop-in. A burst-median rule would also move frames of auto-ISO bursts that straddle 1250/1600.
The ISO rule already mixes the two box sources inside such bursts. That is an open item, not part of this change.

## 4. Held-out test (5ar / 5at harness)

Setup:
- Terms T8+td, sqrt weights.
- Stage A and stage B refit leaving one scene out on H, C, P and R. V1 + V2 are scored with the all-rows fit.
- 2452 decided pairs: H 1108, C 323, P 47, R 902, V 72.
- Both box sources are measured by one library call on the same region; the RAW `es_n50` is the RAW grey's, not
  `track.measure`'s.
- The switch is applied per burst in the harness: the ISO arm on the burst's EXIF ISO, the noise arm on its median sn_ref.

**Reproduction:**

| | this run | 5ar |
|---|---|---|
| iso<1600, fit sets below ISO 1600 | 87.4 | 87.4 |
| shrink, fit sets below ISO 1600 | 85.1 | 85.1 |
| iso<1600, V below ISO 1600 | 73.5 | 73.5 |
| shrink, V below ISO 1600 | 61.2 | 61.2 |
| fit pairs below ISO 1600 | 262 | 262 |
| V pairs below ISO 1600 | 49 | 49 |

**Bursts that change side against the ISO rule at the same equivalent:**

| cut | bursts | which |
|---|---|---|
| 800-eq | 1 | V1 ISO 800 |
| 1250-eq | 3 | P ISO 1000, R 1250, V1 1250 |
| **1600-eq** | **0** | |
| 2000-eq | 1 | P 1600 |
| 3200-eq | 1 | P 3200 |

In-burst agreement %. Burst bootstrap 95 % CI, paired on the same pairs, difference against iso<1600:

| group (pairs / bursts) | iso<1600 (merged14) | sn<1.70 | shrink | sn<800eq | sn<1250eq | sn<2000eq | sn<3200eq |
|---|---|---|---|---|---|---|---|
| all fit sets (2380/111) | 80.3 | **+0.0 [+0.0, +0.0]** | -0.1 [-0.5, +0.3] | +0.1 [-0.3, +0.4] | +0.0 [-0.4, +0.3] | -0.0 [-0.2, +0.1] | -0.1 [-0.7, +0.4] |
| fit ISO < 1600 (262/29) | 87.4 | +0.0 | -2.3 [-5.0, +0.5] | -0.4 [-1.8, +1.4] | -1.1 [-2.0, +0.0] | +0.0 | +0.0 |
| fit ISO 1600-3200 (346/26) | 87.0 | +0.0 | +0.3 [+0.0, +1.0] | +0.6 [+0.0, +1.4] | +0.9 [+0.0, +1.8] | +0.0 [-0.7, +0.9] | -1.4 [-4.3, +0.8] |
| fit ISO 3201-6399 (215/9) | 72.1 | +0.0 | +0.5 | +0.5 | +0.5 | +0.0 | +0.0 |
| fit ISO >= 6400 (1557/47) | 78.7 | +0.0 | +0.1 | +0.0 | -0.1 | -0.1 | +0.1 |
| H (1108/21) | 82.9 | +0.0 | +0.1 | +0.2 | +0.1 | +0.0 | +0.2 |
| C (323/38) | 91.6 | +0.0 | +0.0 | +0.3 | +0.3 | +0.0 | +0.3 |
| P (47/9) | 95.7 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 |
| R (902/43) | 72.2 | +0.0 | -0.3 | -0.1 | -0.2 | -0.1 | -0.7 [-2.1, +0.6] |
| V all (72/20) | 70.8 | **+0.0 [+0.0, +0.0]** | -8.3 [-15.9, -1.5] | -5.6 [-12.0, +0.0] | -1.4 [-4.5, +0.0] | +0.0 | +1.4 [+0.0, +4.5] |
| V ISO < 1600 (49/13) | 73.5 | +0.0 | -12.2 [-23.3, -2.7] | -8.2 [-17.0, +0.0] | -2.0 [-7.0, +0.0] | +0.0 | +2.0 [+0.0, +7.0] |
| V ISO 1600-5000 (20/6) | 70.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 | +0.0 |

Checks on the same comparison:
- **Scene-level bootstrap** (64 fit scenes, 18 V scenes) gives the same picture:
  - sn<1.70 minus iso<1600: +0.0 [+0.0, +0.0] on both.
  - shrink on V: -8.3 [-15.6, -1.8].
  - 3200-eq on V: +1.4 [+0.0, +4.8].
- **The ISO-cut sweep** on the same harness gives the same pattern: iso<800 V -5.6, iso<1250 V -4.2, iso<2000 +0.0,
  iso<3200 fit ISO 1600-3200 -1.4 and V +1.4.
- **Card sweeps** (26 sweeps up to ISO 3200, mean Spearman against the agent-derived geometric u):
  - iso<1600 and sn<1.70: 0.919.
  - shrink: 0.918.
  - 3200 cuts: 0.927 (+0.007).
  - All others within 0.002.

Reading:
- The noise cut reproduces merged14 exactly on the owner's pairs.
- Moving the cut down costs V pairs.
- Moving it up to the 2000 equivalent changes nothing measurable.
- Moving it to the 3200 equivalent is a trade inside the CIs: -1.4 on the fit sets at 1600-3200, +1 V pair, +0.007 on the
  sweeps.
- There is no evidence for another place. 1600-equivalent stays.
- The data cannot resolve 1600 against 2000 against 3200 better than about +-2 points.

## 5. Cross-body sanity (local files only)

Sources:
- `body-samples/` holds R1 (8), R5 (9) and R5 Mark II (3).
- `review/r52-samples/downloads/canon` holds one R8 and one RP.
- An exiftool sweep of the local roots finds no R6, R6 Mark II or R6 Mark III file. Those exist only on the external drive,
  which this run did not read.

Method:
- sn_ref is computed from each file alone (`framenoise.measure_file`; `line_ok` passes on all but the RP).
- On 4 park1 frames this matches the runtime's stored `rb_sn_ref` within 0.4-0.6 %.
- The crossing ISO solves `K^2 (g ISO m + b(ISO)) / m^2 = 1.70^2`, with `g = a / ISO` from the file. `b` is either 0
  ("shot") or `b_s (ISO / ISO_s)^2` ("read", read noise constant in electrons).
- Both are inferred extrapolations from single files. The solver is checked on a synthetic body (recovers ISO 2000 exactly).

| body | files (ISO) | sn_ref | crossing ISO, shot / read model | ISO side at 1.70 |
|---|---|---|---|---|
| R5 Mark II | 1000, 1000, 5000 (body samples); park1 1250 x2, 1600 x2 | 1.42, 1.42, 3.50; 1.64, 1.64, 1.87, 1.87 | 1300-1510 / 1270-1400 (true boundary: medians interpolate to about 1360) | <= 1250 JPEG, >= 1600 RAW (as the ISO rule) |
| R5 | 800 x3, 1600, 12800 x3, 25600, 51200 | 1.32-1.46, 1.88, 5.5-6.2, 9.3, 14.2 | 1090-1355 / 1080-1340 | <= 1000 JPEG, >= 1600 RAW; ISO 1250 near the cut (about 1.65 inferred), may split |
| R1 | 12800, 16000, 20000 x2 (also 51200-65535) | 3.73, 4.18, 4.95, 5.04 | 2400-2775 / 2385-2750 from 12800-20000 (1880-2825 using all) | <= 2000 JPEG, >= 3200 RAW, 2500 near the cut |
| R8 | 6400 | 2.82 | 2365 / 2355 | <= 2000 JPEG, >= 2500 RAW (one file) |
| RP | 100 | none: the slope fit fails (a < 0, 2 bins) | - | no sn_ref: J5, the switch is moot |

Reading:
- The two 24 MP bodies (R1, R8) cross about 0.8 stop higher than the 45 MP bodies.
- The pixel-area ratio (1.86, inferred from 6000 x 4000 against 8192 x 5464 on a full-frame sensor) predicts about 0.9 stop
  at equal well capacity per area.
- So the noise key moves the switch on those bodies by roughly a stop.
- The R5 and the R5 Mark II agree within a few percent at the same ISO.
- Whether a stop higher is right for the R1 / R8 JPEG is untested: there are no pairs on those bodies.

## 6. Constants and the change for sparrow

1. Add `SN_JPEG_MAX = 1.70` in `field/merged.py`, next to `JPEG_ISO_MAX`.
   - Comment: Reference-Exposure Noise below which the box inputs come from the embedded JPEG box; reproduces EXIF
     ISO < 1600 on the R5 Mark II (1 of 12,012 frames differs).
   - Keep `JPEG_ISO_MAX = 1600` as the fallback.
2. Change `field/rawgate.py` as follows:
   - `jpeg_box(sn_ref, iso)`: `sn_ref < merged.SN_JPEG_MAX` when sn_ref is finite and > 0, else the old ISO rule.
   - In `merged_inputs`, call `jpeg_box(sn, r.get('iso'))` with the `sn` it already computed. This is the only decision
     point: track, pairscore, libview and librows all read `box_src` from `merged_inputs`.
3. Decide per frame, not per burst. This is the measured drop-in. The burst-median variant moves auto-ISO bursts and is a
   separate decision.
4. Bump `merged.MODEL_V`, proposed `merged14n`.
   - The scored inputs change on some frames: on the owner's frames, 1 of 12,012, plus any other body.
   - `pairscore`'s cache key already includes `MODEL_V`.
   - Set `librows.REACH_V` to the new name (the reach numbers do not move: no pair frame changes side). Otherwise rerun
     `term_reach.py`.
   - No `GATE_V` or `CACHE_V` bump: no stored column is added or read differently, since `rb_sn_ref` is already stored.
5. Weights: stage A, stage B and `K_SLOPE` stay. The refit is identical because no pair burst changes side.
6. Docs: replace "below EXIF ISO 1600" with "Reference-Exposure Noise below 1.70 (ISO 1600 on the R5 Mark II)" in:
   - `merged.py` (module docstring, `_box_z`)
   - `rawgate.py` (`merged_inputs`, `mg_box_src`)
   - `track.py` comments
   - `fusion_user.py`
   - `docs/viewer/ALGORITHMS.md`
   - `docs/STATUS.md`
7. Test:
   - Units: sn_ref 1.69 / 1.71 / NaN with ISO 1250 / 1600.
   - Headless: one R5 Mark II folder at ISO 1250 and 1600, `mg_box_src` unchanged against merged14.

## 7. What is derived, checked, cited, guessed

**Measured** (the counts and the held-out table, local roots):
- The sn_ref tables, the cut search, the frame and burst counts.
- The held-out table.
- The body sn_ref values.
- measure_file against the stored `rb_sn_ref` (0.4-0.6 %).

**Checked numerically:**
- `sn_ref_of` against its closed form, and the crossing solver on a synthetic body.
- The harness reproduces 5ar exactly.

**Inferred:**
- The crossing ISOs of the other bodies (single-file extrapolation).
- The R5 at ISO 1250 near the cut.
- ISO 1600 as the R5 Mark II's ISO-invariance point (from the Dark Strip steps).
- The pixel-area argument.
- That the low-ISO JPEG lead may follow exposure rather than noise.

**Not available:** any R6-family file on the local roots, and any pair on a body other than the R5 Mark II.

## 8. Files

Prototypes (PROTOTYPE, not runtime code):
- `notes/eagle/proto/2026-10-20-ns-thresholds.py`: sn_ref per ISO, the equivalent cuts (per frame and per burst median), and
  the frames that change side per set and ISO.
- `notes/eagle/proto/2026-10-20-ns-eval.py`: the held-out harness with burst-level switch rules (ISO cut, noise cut, shrink),
  the cut sweep, the scene bootstrap and the card sweeps.
- `notes/eagle/proto/2026-10-20-ns-bodies.py`: sn_ref of single files of any body and the crossing ISO; it runs a synthetic
  self-test first.

Rerun (local roots of `testsets/_copies/ROOTS.md`, cores 8-11; scratch `<magpie-data>/eagle-nswitch`, cleaned after this
run):
1. Copy the picks: `algo-help-b/picks/{H,R5,C,P,V1,V2}.csv` as `picks/H`, `picks/R` and `live/`. Also copy
   `frames_u.csv`, `ugeo.json` and `rate-2026-10.json`.
2. Build `sweeps.json` with `2026-10-19-m14-sweeps.py --iso-max 3200`.
3. Run `2026-10-20-et-score.py` on the six sets plus the sweeps (two or three processes) and merge the caches.
4. Run `ns-thresholds.py` with `--park` on the `rb_sn_ref` af_field tables of park1 and park30sep.
5. Run `ns-eval.py --thr-json thr.json` with `M14_TERMS=T8+td M14_WEIGHT=sqrt`.
6. Run `ns-bodies.py` on the body files.
