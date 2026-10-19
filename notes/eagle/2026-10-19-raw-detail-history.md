# RAW Detail history: where it "started failing at normal ISO" (eagle, 2026-10-19)

Question (owner, through magpie): RAW Detail (`lum_r2post`, `lum_z2_log10`) "started out strong". Where did it start
failing at normal ISO, and why? Was the retirement on 2026-10-18 based on a real drop, or on a change of measurement,
data set or labels? Could a fixed version come back?

Labels: the 854-set grades, the round-3 zone picks, the near-miss grades and the pair picks are all **human** (the
owner's). The stack ordering by the Fusion logit in section 4 is a model proxy, not a label. The content descriptions
are **agent** descriptions.

## 1. Verdict

No code change broke RAW Detail at normal ISO. Its definition stayed the same from 2026-09-28 to its retirement. The
noise-slope swap moved `lum_r2post` by +-0.002, the Diffraction Correction is constant inside a burst, and the Edge
Gated Cross change was reverted after three days. What changed is where the reading was used and what it was measured
on:

1. **It was never tested below ISO 1600.** When it was "strong" (854 set: AUC 0.879, within-burst pair accuracy 0.90
   at ISO 1600-5000), the model did not run below ISO 1600 at all; the JPEG model J5 scored those frames. The 854
   set's band below ISO 1600 held 50 frames, all graded sharp.
2. **The first human look below ISO 1600 was bad.** On the round-3 zone picks of 2026-10-06/07, RAW Detail agreed on
   1 of 14 low-ISO zones (0.07): it called 10 of the 11 zones the owner saw as soft sharp. The JPEG agreed on 0.93.
3. **merged10 (2026-10-11) made it count below ISO 1600 anyway.** This is `971db56`, the move to RAW-only scoring. It
   gave RAW Detail the largest Detail weight at low noise and replaced J5 there. The fit used ISO 1600 and up only, so
   nothing measured the change at normal ISO. If the owner saw the score get worse at normal ISO, this is the change.
4. **The pair sets (2026-10-17) exposed a defect it had from day one.** `lum_r2post` is not monotone in defocus: it
   falls near focus, then rises again for frames far out of focus. Two things cause the rise: the posterior pulls a
   fine band lost in the noise to the prior -1.5, and the defocus disc's MTF side lobes (section 4, checked on
   synthetic data). The 854 field bursts held mostly near-focus misses, the falling side where the ratio works. The
   classic full-sweep stack rows compare frames far apart in focus, and there it fails: 38.6 % at ISO 1600-3200. On
   near-focus pairs at normal ISO it still agrees on 77-88 %.

The retirement (2026-10-18) did not rest on a normal-ISO drop. It rested on three things:

- the high-ISO stacks of set H (45 % of all pairs);
- the U-shape on the classic C rows;
- redundancy: added to the refit with the burst terms, RAW Detail gains +0.3 [-0.1, +0.6] points.

It also removed the largest source of *unsure* frames at ISO 6400 and above. The fall from "0.88-0.90" to "50-75 %"
is mostly a change of data and metric, not of the reading. The U-shape is real, but it was always there.

## 2. Timeline

| Date | Commit, version | Change to RAW Detail or its use | Strength measured then (labels) | Source |
|---|---|---|---|---|
| 2026-09-28 | `7349134`, `19f2611` merged (J5+N2 x ISO) | Introduced: G x (R+B) cross spectrum, fine 0.15-0.25 / coarse 0.05-0.10 cyc/px, posterior to -1.5 (sd 0.5), noise a(ISO) table. **Main model only at ISO >= 1600; J5 below.** | Fusion LOBO AUC 0.911 [0.877, 0.937], 854 set (human). `lum_r2post` alone 0.879 [0.847, 0.908]; ISO 1600-5000 0.889; ISO >= 6400 0.877. ISO < 1600: no soft frame, untested. | commit message `19f2611`; KNOWLEDGE 2 (v1) |
| 2026-09-30 | `18523c7` merged3 | ISO gate replaced by the Noise Gate (box noise against the Noise Anchor, 2.3 on park1, about ISO 1600). RAW still off at low noise. | LOBO 0.888 vs 0.901 with the ISO term | commit message |
| 2026-10-06/07 | round-3 rater (`f5b97ed`) | none (evaluation) | Zone picks (human, n 119): v1 0.50 overall; **ISO < 1600 0.07 (n 14)**, JPEG 0.93; ISO >= 6400 v1 0.62, JPEG 0.47. Within-burst pairs, 854: ISO 1600-5000 v1 0.902 (4570 pairs), ISO >= 6400 0.893 (890). | KNOWLEDGE 3, 2 (Edge readings) |
| 2026-10-07 | `3c8d9b2` merged6 | Diffraction Correction: r2 - delta_r2 before the posterior (f-number from EXIF) | Weights unchanged. The shift is constant inside a burst, so pair order cannot change. | commit message; KNOWLEDGE 7a |
| 2026-10-07 | `e936ba6` merged7, `15b51f8` | Frame Noise: per-frame slope a in place of the table (a about 0.6x); own-slope gate contam >= 0.97 | Fusion LOBO 0.905 vs 0.908 (table), -0.003 [-0.007, +0.001]; ISO >= 6400 -0.016. `lum_r2post` unchanged in every ISO band (+-0.002). | commit messages; KNOWLEDGE 2 (NOISE_A) |
| 2026-10-07 to 10-10 | `768284c` (co-authored by Gemini 3.8 Flash), reverted by `f576df5` | Rating pass read RAW Detail through Edge Gated Cross under the same cache version. | Levels moved; the frames named in the revert are park1 ISO 8000-12800 (EXIF checked here). EGC spike: ISO >= 6400 -0.068 [-0.120, -0.025]; 1600-5000 -0.003; < 1600 not tested. | `f576df5`; `notes/2026-10-10-egc-fb-spike.md` |
| **2026-10-11** | **`971db56` merged10** | **RAW-only score; Noise Gate retired. RAW Detail now enters every CR3 frame, including ISO < 1600.** Fit rows still ISO >= 1600. | LOBO 0.914 vs 0.908 (merged9n); ISO >= 6400 0.915 vs 0.884. **ISO < 1600: n 50, one class, untested.** | `field/merged.py` at `971db56`; `notes/2026-10-11-raw-first.md` |
| 2026-10-12 | `1e12741` merged11 | RAW Box shrink (box inputs only). Weights move to the box; z2 weight 0.41 -> 0.14. | Near-miss set (human, 13 bursts): RAW Detail within-burst 0.830, ISO >= 10000 0.835; ISO < 1600 9 pairs, unusable. merged11 weights: `lum_r2post` 1.164 + 0.084 Ln, the top Detail weight at low noise. | KNOWLEDGE 5g; `docs/sharpness_algorithms/raw-detail.md` |
| 2026-10-16/17 | `db34c31` (no co-author trailer), removed by `18cb712` | Noise slope from ISO for a frame without its own line, then removed: per-frame noise only | coverage only | commit messages |
| 2026-10-17 | `34842f2` pair validator | none (new ground truth: pair picks) | Pilot, merged11z (2132 pairs): `lum_r2post` H 48.3, C-full **40.6**, R 72.9; ISO < 1600 78.2, 1600-5000 74.6, >= 6400 51.6. `lum_z2_log10`: < 1600 86.5, 1600-5000 83.6, >= 6400 65.8. | `docs/sharpness_algorithms/raw-detail.md` |
| 2026-10-18 | `4ff8c92` merged12 (`RAW = ()`), `def1deb` | Weight 0, then not computed | Refit: drop `lum_r2post` with no refit +9.2 [+2.8, +13.9] (H +20.0, C-full +14.8, R -2.3 [-4.2, -0.3]); refit without both vs without `lum_r2post` +0.3 [-0.1, +0.6]. The lum terms push against the owner in 19 of 19 H blind spots. Unsure share 24.1 % -> 8.3 %. | KNOWLEDGE 5af, 5ag |
| 2026-10-19 | this note | none | Re-cut and add-on test, sections 3-5 | protos below |

## 3. Re-cut of the pair picks (this run)

Data: copies of the 2026-10-18 `validate.py` score cache (`ps3|t22|merged12b|g15|rgd7`; it still holds `lum_*`) and of
the picks. Read rules from `validate.py`; burst bootstrap, 2000 draws; owner picks (human). Set R is shown apart: its
`100EOSR5` / `101EOSR5` keys may resolve to frames of another card (KNOWLEDGE 5ah). Compression from EXIF `Quality`
(read only): C is all C-RAW (38 bursts, ISO 100-25600), H is all lossless RAW (ISO 6400-51200), P is mixed. C is
therefore the clean normal-ISO test, on the same compression as the 854 set.

Agreement %, [95 % CI] (n pairs):

| Group | ISO | `lum_r2post` | `lum_z2_log10` | `fa_p` | Fusion `logit_crop` |
|---|---|---|---|---|---|
| C gap rows (near focus) | < 800 | 76.7 [64.5, 88.0] (43) | 95.3 [87.8, 100] (43) | 92.1 (89) | 93.3 (89) |
| C gap rows | 800-1599 | 83.3 [66.7, 100] (12) | 91.7 (12) | 87.5 (24) | 91.7 (24) |
| C gap rows | 1600-3200 | 77.8 [69.2, 88.5] (36) | 94.4 (36) | 95.8 (48) | 95.8 (48) |
| **C classic full-sweep rows** | **1600-3200** | **38.6 [35.3, 40.0] (70; 3 bursts)** | 88.4 [84.0, 92.9] (69) | 91.4 (70) | 95.7 (70) |
| C classic rows | >= 6400 | 45.1 [21.1, 60.9] (51) | 70.6 (51) | 92.2 (51) | 90.2 (51) |
| P + V1 + V2 (field) | < 800 | 87.5 (8) | 87.5 (8) | 66.7 (21) | 78.3 (23) |
| P + V1 + V2 | 800-1599 | 80.0 (15) | 80.0 (15) | 63.2 (38) | 73.7 (38) |
| P + V1 + V2 | 1600-3200 | 84.6 [68.2, 97.1] (26) | 92.3 (26) | 78.8 (33) | 94.4 (36) |
| H (stacks) | >= 6400 | 48.3 [45.2, 51.4] (1088) | 63.7 [59.1, 68.0] (1035) | 63.4 (896) | 93.2 (1108) |

- At normal ISO on near-focus pairs `lum_r2post` agrees on 77-88 %, as on the 854 field bursts. The failure is
  confined to pairs that span a deep focus sweep. Classic rows exist in C only at ISO 1600-3200 (3 bursts) and
  >= 6400, so the "C-full 40.6" headline is a full-sweep result, not a low-ISO one. With 3 clusters the CI is too
  narrow to trust.
- `lum_z2_log10` stays monotone and strong at ISO <= 3200 on every group (88-95 %).
- Coverage is a separate normal-ISO weakness. In the pair scoring, RAW Detail is missing on 36 of 84 C frames below
  ISO 800 (43 %), 9 of 22 at 800-1599, and 6 of 632 at ISO >= 6400. Cause: on a crop, `rawgate.features` (line 491 at
  `def1deb^`) used only the frame's own slope when `framenoise.own_ok` passed, else NaN. At low ISO, texture fails the
  contam >= 0.97 gate (the quincunx a is +32 % at ISO 100 with texture, KNOWLEDGE 4). The runtime folder pass filled
  the slope from the folder pool, so this is mainly an artifact of how the pairs were scored. The missing frames are
  not biased in rank (median relative rank 0.5 against 0.6).

## 4. Why `lum_r2post` is U-shaped in defocus

Per C / H stack, frames ordered by the Fusion logit on the crop (a model proxy that agrees with the owner on 93 % of
pairs), median change from the stack's best frame:

| Set, ISO | rank 1-2 | rank 3-5 | rank 6-11 | rank 12+ |
|---|---|---|---|---|
| C, ISO 1600-5000 (5 stacks) | r2 -0.33, z2 -0.43 | r2 -0.55, z2 -1.00 | **r2 -0.23**, z2 -1.50 | |
| C, ISO >= 6400 (4) | -0.33 / -0.39 | -0.55 / -0.73 | **+0.13** / -0.87 | |
| H (21) | -0.08 / -0.14 | -0.11 / -0.31 | **+0.09** / -0.50 | **+0.17** / -0.79 |

`lum_z2_log10` falls monotonically. `lum_r2post` turns back up, and above the best frame in H and in C at ISO
>= 6400.

Mechanism (derived, then checked on synthetic data; proto `2026-10-19-rawdetail-ushape.py`). The model: a scene
blurred by a 0.75 px Gaussian floor and a uniform defocus disc of diameter d, then two independent Poisson-Gaussian
draws with R5 Mark II-like noise lines, read by the runtime formulas. Outline scene, `lum_r2post` from d = 0 to 24 px:

- ISO 200: -0.87, -1.08, -1.47, -2.30, -2.49, -2.17, -1.81, -1.65
- ISO 3200: -0.86 ... -1.66, then -1.07 at 24 px

Two causes:

1. **The posterior pulls toward the prior mean.** Once the fine band is under the noise (z2 small), the reading goes
   to the prior -1.5. That value sits inside the range of sharp outline-dominated boxes (round-3 user-sharp tiles read
   -1.45 to -1.65, KNOWLEDGE 5g), so a far-defocused frame reads "average detail", as high as a sharp one.
2. **The defocus disc's MTF has side lobes.** Past the first zero (f = 1.22 / d) the fine band recovers relative to the
   coarse band. At ISO 200 the raw ratio itself climbs from -2.52 (d = 8) to -1.88 (d = 16) before any prior acts.
   This is why the failure shows at normal ISO, where z2 stays high enough to trust the side-lobe ratio.

Fix tried: a "no detail" prior of -3 instead of -1.5. It removes most of cause 1 but not cause 2. At ISO 3200 d = 24
still reads -1.88 against -3.00 at d = 6-8, and at ISO 200 texture reads -1.78 at d = 24 against -2.12 at d = 8. A
fine-to-coarse band ratio cannot be monotone over a deep focus sweep.

## 5. Could a fixed version come back?

Add-on test (this run; proto `2026-10-19-rawdetail-history-recut.py`, `ADDON=1`). The score is the shipped crop
logit plus w (x - burst median of x), with one weight fitted leave-one-burst-out on the pair log-likelihood. Sets C,
P, V1 and V2 plus H, 1550 pairs, 88 bursts:

| ISO | `lum_z2_log10` term, paired diff (points) | `lum_r2post` term |
|---|---|---|
| < 1600 (174 pairs) | -0.6 [-1.9, +0.0] | +0.0 [+0.0, +0.0] (w about -0.05) |
| 1600-5000 (185) | +0.0 | +0.0 |
| >= 6400 (1191) | -0.3 [-0.7, +0.2] | +0.0 |

Caveat: the base logit is in-sample on H, C and P (merged12 was fitted there), so the room for any add-on is small.
The result agrees with the 2026-10-18 refit (+0.3 [-0.1, +0.6]) and the burst-relative lum variant (-0.2).

Recommendation:

1. **Do not restore `lum_r2post`** in any form tried: posterior to -1.5, floor prior, burst-relative. Its defect is
   built into the band ratio. Burst Octaves and Green Detail already carry the burst-relative multi-band information
   and win on the same pairs.
2. **`lum_z2_log10` is the part that "started out strong" and still is at ISO <= 3200** (88-95 % on C, 80-92 % on
   field bursts). It adds nothing to the Fusion Score once the burst terms are in. Its only plausible return is as a
   single-frame reading where no burst term exists (`logit_alone` at ISO < 1600 is 77.6 %). Test it on the 26 stacks
   against u_geo (best-frame absolute blur, KNOWLEDGE 5ak) and on the validation set. Kill rule: no Spearman gain
   over `es_n50` / `x_E` on u_geo, or a paired pair-agreement CI below 0 in any ISO band.
3. **The normal-ISO question that remains open is merged10's, not RAW Detail's.** The JPEG model J5 was replaced
   below ISO 1600 on 2026-10-11 without a test, and round 3 had J5 at 0.93 there. Measure J5 (JPEG fa_p, fa_tile75)
   against the shipped score on the ISO < 1600 pairs (C gap rows, P, V2: about 170 pairs, 34 bursts). That needs a
   JPEG box column in `pairscore`. Kill rule: if J5 is not above the shipped score with a CI excluding 0, nothing to
   restore.
4. If RAW Detail is ever re-scored on pairs, score it with the folder's noise chain, not the crop's own slope. Below
   ISO 1600, 40 % of frames had no reading.

## 6. Checked, derived, cited, guessed

- Checked numerically: the re-cut tables (cached scores, `validate.py` rules), coverage counts, the stack rank table,
  the synthetic U-shape and the floor-prior variant, the add-on test, and the compression per set (EXIF, read only).
- Derived: the posterior and side-lobe mechanism, and that a per-burst constant (Diffraction Correction) cannot change
  pair order.
- Cited: every pre-2026-10-19 number, from commit messages, `docs/sharpness_algorithms/raw-detail.md` and KNOWLEDGE
  sections 2, 3, 5af and 5ag.
- Inferred, not tested: that merged10's low-ISO extension is what the owner noticed. There is no paired human
  measurement of J5 against merged10+ below ISO 1600 (item 3).

Prototypes (PROTOTYPE, not runtime code):

- `notes/eagle/proto/2026-10-19-rawdetail-history-recut.py`: the re-cut, the stack rank table, and the add-on test
  (`ADDON=1`).
- `notes/eagle/proto/2026-10-19-rawdetail-ushape.py`: synthetic U-shape; `FLOOR=1` runs the floor-prior variant.
