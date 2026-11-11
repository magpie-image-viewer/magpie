# Maths-audit spikes, findings 4 and 8 (eagle, 2026-11-11)

Brief: magpie, from `notes/2026-11-11-maths-audit.md` findings 4 (RAW Edge Width as a hard minimum) and 8 (noise inflates the
Box Edges local range). Owner: "Fix all of them, cache rebuilt is cheap, check how the scores react." Branch `eagle-audit-spikes`
from main 1d237fb. Scripts and outputs in `<magpie-data>/eagle-audit-spikes/`; runs pinned to CPUs 8-15. No runtime code edited.

## Job A: RAW Edge Width as a credible bound — KILLED, the bound stays as shipped

Form, set before the run (no second form): u = min(u2, max(u_ew + sd_ew(Ln), u_floor)), sd_ew = `levelv3._sigma(EW['sg'], ln) /
EW['b']` (1.36 log2 px at Ln <= 0). At the floor (ew_s <= 0.40) the base is the posterior with the censored floor term, as shipped.
Frames with no posterior (u2 None) keep the EW reading alone (nothing to bound). Info form "bound off": u = u2. Prototype
`notes/eagle/proto/2026-11-11-ew-bound.py`; levelcheck adapter `analysis-scripts/levelcheck/cand_ewbound.py` (env `EWBOUND_FORM`).

Data: owner pair ratings (HUMAN), 869 frames of `hiiso-review-2026-11-11/dump.json`; ship parity 869/869 with the dump's v3_S. The
shipped bound sets u below u2 on 223 frames; EWSD changes S on 199 (H 112, C 74, P 13), bound off on 213.

### K1 rank (owner pairs, human; S as shown; paired against ship)

| Stratum | EWSD - ship, points [burst CI] | scene CI |
|---|---|---|
| all | -0.2 [-0.9, +0.5] | [-0.8, +0.4] |
| H | -0.3 [-1.0, +0.6] | |
| C | -0.2 [-1.7, +1.2] | |
| P | +2.1 [+0.0, +6.8] | [+0.0, +4.1] |
| H 6400 | -1.1 [-2.3, -0.3] | [-2.3, -0.3] |
| H 51200 | -1.0 [-1.8, +0.0] | |

Bound off (info): all +0.4 [-0.4, +1.3]; P +7.4 [0, +17.9]; H 51200 -1.5 [-4.9, -0.4].

Ground Truth Fusion Order Stability (1,478 owner pairs, H, C, P; recomputed from the dump at main):

| Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
|---|---|---|---|---|
| Ship (level v3) | 1141.5/1478 (77.23%) | 0 (0.00%) | 272.5/324 (84.10%) | 0 (0.00%) |
| EWSD | 1139.0/1478 (77.06%) | 55 (3.72%) (+26, -29) | 267.0/324 (82.41%) | 16 (4.94%) (+5, -11) |
| Bound off (info) | 1147.0/1478 (77.60%) | 67 (4.53%) (+37, -30) | 270.0/324 (83.33%) | 21 (6.48%) (+10, -11) |

**K1 FIRES**: H 6400 has a CI entirely below 0 (burst and scene), and the P gain's CI touches 0 rather than lying above it.

### K2 levels (`lv_EWSD.md` against `eagle-cutoff2/lv_ship.md`)

- Eye (owner eye boxes, human): 20/26 FAIL (ship 21/26 PASS); owner-sharp eyes at Soft or worse 1/15 (R52_0580: Sharp 82.3 ->
  Soft 31.7, u2 2.20, ue 0.39); AUC 0.779 (ship 0.809). Also R52_1159 Sharp 100 -> Probably sharp 63.6, R52_2139 100 -> 51.2,
  R52_2023 100 -> 78.7, R52_0882 (owner likely) 85.4 -> 45.4.
- Diag: Case 5 R52_1343 81 -> 63 FAIL; Case 7 R52_2193 81 -> 48 FAIL; Case 8 R52_0031 51 -> 26 and R52_0032 100 -> 47 (Case 8
  already fails at ship); Cases 2, 3, 4, 6, 9 PASS.
- N (owner near-miss grades, human): within one level 131/134 (ship 132/134); 65 N frames missing from the run.

**K2 FIRES** (eye FAIL with an owner-sharp eye at Soft; Cases 5 and 7 FAIL).

### K4 Burst Octaves (reference owner-endorsed 2026-11-11, not a per-frame owner rating)

Far Sharps 0/199 for EWSD and bound off (ship 0). **K4 PASS.** C peaks Sharp 21/23 -> 19/23 (C >= 6400: 7 -> 5); H peaks 0/8 in
every form.

### Mechanism

On the in-focus eye boxes and diag frames the EW reading sits far below the posterior (R52_0580: ue 0.39 vs u2 2.20 log2 px). The
hard minimum is what keeps them Sharp; adding one sd of EW scatter hands them back to the posterior, which reads them soft. The
statistical argument (the minimum of two noisy readings is biased sharp) holds, but on the owner's levels the posterior is the more
biased of the two on these frames, so the sharp-side EW is doing useful work. Bound off helps P and hurts H 51200 and the same
eyes. Verdict: the bound stays as shipped; no second form (brief).

## Job B: does noise inflate the Box Edges local range? — YES, contrast-dependent; kill does not fire

All of Job B is synthetic: no labels, no real frames.

### What the kernel computes (sharplib `src/kernels_impl.inl`, legacy_es_q75)

- MG: |central-difference gradient| of the uint8 Scoring Tone grey Y at full res. RG: 11 x 11 max - min of the 2 x 2-binned Yb,
  **not** the blurred Ybs (Ybs/RGs feed only es_n/es_c). The audit text's "half-res window" is right; any blur assumption is not.
- Gates: structure-tensor coherence >= 0.7 (tensor blurred 0.75 half-px), RG >= the fixed floor of 40 grey levels AND RG >= the Noise
  Range Floor map. Both floors apply.
- Tile statistic: cells tile/4, tiles of 4 x 4 cells over 16 grid offsets; >= 400 (tile/160)^2 candidates; top 10 % by MG (>= 40
  (tile/160)^2); tile value = median MG/RG; reading = q75 over tiles; two-pass = geometric mean at 120 and 240 px.

### Setup

Straight edges, sigma 0.5 / 0.7 / 1.0 / 1.5 sensor px, through the real path: Bayer mosaic with a Poisson-Gaussian noise line,
Box Shrink, luma, Scoring Tone grey, NRF, then `cppbox.measure_u8_2p` / `sharp_measure_tiles_nf`. 20 draws per cell. Noise lines
(var = a m + b, DN): ISO 12800 a 34.8, b 8827 and ISO 25600 a 68.0, b 34504 (KNOWLEDGE 5u); ISO 6400 a 17.4, b 2126 (a scaled by
ISO, b = (2.65 a)^2 per KNOWLEDGE 5ab: inferred); ISO 100 a 0.272, b 19 (KNOWLEDGE). Background 1060 DN green; black, white and
matrix from an R5 Mark II card file (metadata only, read only). Binned grey noise sd at grey 118: 0.38 / 2.77 / 4.23 / 6.69 for
ISO 100 / 6400 / 12800 / 25600. Contrasts 8, 12, 16, 24, 32, 64 sd plus noise-free; the largest that fits on the 8-bit grey
(background median 118) is 47.6 sd at 6400, 31.1 at 12800, 19.7 at 25600, so 64 sd (and 32 sd above 6400) was replaced by the
largest feasible contrast. Reference: the noise-free reading of the same edge without Box Shrink (contrast-free within ~0.05 log2,
`b_probe.txt`); below the 40-level floor, the edge at 48 levels as proxy.

### Results (real kernel; bias = noisy mean - noise-free reference, log2 steepness)

| ISO | sigma px | bias by contrast (sd) |
|---|---|---|
| 12800 | 0.7 | 8: -0.436, 12: -0.394, 16: -0.318, 24: -0.168, 31.1: -0.095 |
| 12800 | 0.5 | 8: -0.476 ... 31.1: -0.058 |
| 12800 | 1.0 | 8-12: -0.30 to -0.33 ... 31.1: -0.137 |
| 12800 | 1.5 | -0.02 to -0.14 |
| 6400 | 0.7 | 12: -0.427 ... 47.6: -0.016 |
| 25600 | 0.7 | 8: -0.416 ... 19.7: -0.193 |

Scatter sd over draws 0.005-0.026. Missing: 0/20 everywhere except 8 sd at ISO 6400 (22 levels, under the 40 floor): 20/20.
ISO 100: every contrast (3-24 levels) is under the 40-level floor, all readings missing; ISO 100 is not measurable this way.

**Kill rule** (0.7 px, ISO 12800, 8 sd vs 64 sd differ by < 0.15 log2): 64 sd is infeasible; 8 sd vs the largest feasible 31.1 sd
differ by 0.34 log2 (vs 24 sd: 0.27). **Does not fire.**

In u through the BE line (b 0.296): 0.34 / 0.296 = 1.15 log2 px between a weak and a strong edge of the same blur; the 8 sd bias
alone (-0.44) is about 1.5 log2 px blurrier. The level's drift term (-0.198 per Ln) removes only the average over contrasts.

Side observation: the noise-free reading WITH Box Shrink is itself contrast-dependent (12800, 0.7 px: -2.40 at 8 sd vs -1.63 at
31 sd), i.e. the shrink over-shrinks a clean low-amplitude signal. With noise present it barely matters (gradient side ~0), but it
is a second contrast dependence worth a look when the shrink is audited.

### Emulation and correction (numpy, `b_emul.py`; NOT the kernel)

- Parity with the kernel: within 0.014 log2 on noisy, 0.007 on noise-free images.
- Split of the bias: range side -0.17 to -0.58 (dominant); gradient/selection side ~0 at >= 12 sd, +0.10 to +0.27 at 8 sd.
  Confirms the range-inflation hypothesis.
- Edge-window noise excess c = E[RG_noisy - RG_clean] ~ 4.64 sd at grey 118; c/sd 3.7-4.7 across grey levels (audit's derived
  4.6-5.1 consistent).
- Correction steepness = MG / (RG - c(g)), gate unchanged (noise-only windows not lifted). Bias vs the true edge:

| ISO, sigma | contrasts (sd) | uncorrected | corrected |
|---|---|---|---|
| 12800, 0.7 | 8 / 12 / 16 / 24 | -0.434 / -0.387 / -0.308 / -0.163 | +0.241 / +0.079 / +0.045 / +0.070 |
| 6400, 0.7 | 12 / 16 / 24 | | +0.03 / +0.02 / +0.04 |
| 6400, 1.0 | 12 / 16 / 24 | | +0.12 / +0.01 / +0.00 |
| 25600, 0.7 | 8 | | +0.26 |
| 25600, 1.0 | 8 | | +0.38 |

  Removes most of the contrast dependence at >= 12 sd; over-corrects edges just above the floor (8 sd: +0.24 to +0.38) because the
  top-10 % MG selection is biased up there; reads slightly high overall. Minimum denominator 15-31 levels (positive).
- Noise-only flat images: 0 half-res samples pass the gate in kernel, emulation and corrected emulation, so nothing is lifted. Weak
  test: real dark tone-lifted boxes pass about 1 %.

### Recommendation

Worth a real-frame test (audit fix 6): through-focus ladders and H pairs at ISO >= 6400, with c(g) from the frame's own NRF
table. Expect the 8 sd over-correction to need either a selection-bias term or a slightly smaller c; do not tune c on named frames.
Any change moves the BE line (a, b, c refit), `CACHE_V`, `GATE_V` and needs a sharplib export.

## Not verified

- Job A: card set not run; 65 N frames missing; through-focus ladders not run; P CI from 12 bursts only.
- Job B: no real frames; ISO 100 unmeasurable (under the 40 floor); one body's metadata; ISO 6400 and 100 noise lines partly
  inferred; the emulation's tile spans approximate the kernel's; correction tested only in the emulation; 64 sd infeasible.

## Files (`<magpie-data>/eagle-audit-spikes/`)

`lib.py`; Job A: `a_rank.py` (`a_rank.txt`, `a_rank_S.json`), `a_levels.py` (`a_levels.out`, `lv_EWSD.*`), `a_bo.py` (`a_bo.txt`);
Job B: `b_edges.py` (`b_edges.txt`, `b_edges_100_6400_12800_25600.json`), `b_probe.py` (`b_probe.txt`), `b_emul.py`
(`b_emul_{6400,12800,25600}.txt`).
