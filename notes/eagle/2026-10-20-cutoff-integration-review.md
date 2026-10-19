# G1 x G2 cutoff: consistency check and integration spec (eagle, 2026-10-20)

Scope: every evaluation of the cross-spectrum cutoff read together; ONE reading spec for the C++ port and ONE merged15 integration spec. Labels: pair picks = **human** (owner); Content Stability, stack u from geometry and the S/ISO splits of 5ap = **agent**-made or derived, marked where used. Nothing here was run on real frames; the only run is the synthetic reference in `notes/eagle/proto/2026-10-20-cutoff-spec-ref.py` (taskset 12-15, scratch removed).

## 0. Answer

1. Ship the reading **cut_i** (z = 3 crossing interpolated), on the **half plane**, 40 bins to 0.25 cycles per sensor px, Tukey 0.25, plane detrend, first run from bin 2, `x = log2(f_cut_i)`. It is the only variant that was held out as an add-on (cut_run +1.2 [+0.0, +2.3], cut_i +1.1 [-0.0, +2.3]; 5as). cut_m14 (z >= 2, both halves, 20 bins) is not the shipped variant and was neutral in its own harness.
2. Use it only as a **burst-centred Stage-A pair of terms, `cut` and `Lx_cut`** (14 terms). Not in Stage B, not absolute (5ap killed that).
3. The held-out evidence is **marginal** (lower CI bound +0.0, V +2.8 [-2.7, +7.9]). Merging is justified only through the pre-registered acceptance in section 4; the 5as kill rule stands unchanged.
4. The "reuse of the Empty Target spectrum" in 5as is **not free as written**: the stored `raw_td` holds three band sums only. Share the FFT code, not the stored numbers; a new stored field and version bumps are needed (section 3.3).

## 1. Consistency check

Each row: what disagrees, where, which reading wins, what to do.

| # | Contradiction or ambiguity | Where | Resolution |
|---|---|---|---|
| 1 | Three cutoff definitions under one name. cut_m14: 20 bins, both Hermitian halves, z >= 2, from bin 1, fallback 0.00625. cut_run: 40 bins, half plane, z >= 3, from bin 2, fallback fc[2]/2 = 0.0078125. cut_i: cut_run with the crossing interpolated. | `2026-10-19-m14-score.py` (20-bin spectrum, `keep = (fy != 0) & (fx != 0)`), `2026-10-19-m14-eval.py cutoff_f(zmin=2.0)`; `2026-10-20-cutoff-lib.py cutoff_run`; `2026-10-20-cgd-eval.py cut_interp`; research note section 2 | cut_i is the spec. The m14 row of `merged14-design.md:71` is cut_m14 and must not be quoted for the shipped reading. |
| 2 | z definition. m14 summed both halves of a Hermitian plane: its z is sqrt(2) high, so its z >= 2 is z >= 1.41 on the half plane. 5ao calls it "z >= 2". | `merged14-design.md:151`; KNOWLEDGE 5ap (Hermitian-halves bug) | Half plane, z = sum Re X / sqrt(sum Im^2 X) >= 3 per bin. Null z sd 1.063 (20 draws, checked here; 1.075 in the research note). |
| 3 | Evidence disagrees in sign on the same idea. m14 harness: T8 + td + cutoff (sqrt weights) 79.8 vs T8 + td 80.1, i.e. -0.3 (cut_m14). cgd harness: +cut +1.2 [+0.0, +2.3]. | `merged14-design.md:70-71`; `cutoff-vs-gdbo.md:88` | Different variant, pairs (2381 vs 2453, V2 added), harness. Never run side by side. Acceptance step 1 runs cut_m14 as a control in the cgd harness. Until then the gain is "variant or harness", not established. |
| 4 | 5as says "the Empty Target FFTs already hold the spectrum". `raw_td` stores only three band sums of Re, nb, N, kappa, m: no Im^2, no radial bins. The band edges 0.03 and 0.08 are not bin edges of the 40-bin grid (0.03 / 0.00625 = 4.8). | `cutoff-vs-gdbo.md:36`, KNOWLEDGE 5as (Cost line); `field/emptytarget.py` pack / band masks | Wrong as worded. Reuse = the same windowed FFTs in the same pass (cost saved), a new stored field (S, V per bin). tdm and tdf cannot be rebuilt from the 40-bin S. |
| 5 | Headline figure left stale: "vs bl_rel +4.8 [-5.1, +12.8]" in the verdict, +4.5 [-7.5, +14.5] in the tables and KNOWLEDGE. | `cutoff-vs-gdbo.md:20` vs `:72` | Tables win (+4.5). Doc fix only. |
| 6 | cut_run returns the last passing bin centre (0.24688 when the run reaches bin 40); cut_i returns 0.25. | `cutoff-lib.py cutoff_run`; `cgd-eval.py cut_interp` | cut_i: 0.25. Difference 0.018 in log2: harmless, but the C++ must return 0.25. |
| 7 | x defined as log2(1.22 / f) (blur scale, research note) or log2 f (the add-on). | research note section 2; `cgd-eval.py cut_of` | Equivalent in Stage A: the sign is absorbed by the weight and the constant is removed by burst centring (L times the constant is constant within a burst at fixed ISO). Spec ships `x = log2 f_cut_i`; the blur-scale form is for display only (1.22 / f is the first-zero disc of a disc blur, not a measured blur: real defocus has no zero, 5ap). |
| 8 | Window. All tests used the judged pair crop (480 sensor px square, 240 plane px) fed to the cutoff; production features use the AF-box or zone window of `rawgate._box` (any size, any aspect), the Empty Target on that window. | `2026-10-20-cgd-score.py` header; `field/rawgate.py` `_box`, line 489 | The tested object is a square crop. Spec fixes a square window (3.2) and flags the AF-box evaluation as an open acceptance item. A fixed z threshold reads smaller windows blurrier (research note section 6): the relative order within a burst is only safe when the window is the same across the burst. |
| 9 | ET FFT versus cutoff FFT. Both: black-subtracted green planes, plane detrend, Tukey 0.25, phase shift onto G1. ET keeps both halves and both axis lines out (`off = (|fy| > 0) & (|fx| > 0)`) and bands by radius; the cutoff keeps `fx > 0`, `fy != 0`. | `emptytarget.py` band masks; `cutoff-lib.py cross_spectrum` | Same X, different bin selection. One FFT pair can feed both when the window is identical; ET's mask-weighted window (MASK_BLUR 4) differs from the plain Tukey. |
| 10 | The +3.4 of the TabICL numpy ridge is attributed to "cut, gd_z, bl_rel". It is on fit sets, in one arm. | `tabicl-proto.md:6, 33` | Cut-only share is not separable there. The cut-only held-out figure is 5as (+1.2). Do not add the two. |
| 11 | "As a stage-A term it adds nothing over td (same spectrum)" (merged14 design) against +1.2 add-on over merged14 (which contains td) in 5as. | `merged14-design.md:180`; `cutoff-vs-gdbo.md:88` | Same root as row 3. Cut vs Detail SNR as single readings: -1.0 [-3.3, +0.9] (a tie). The add-on gain, if real, is small and not independent of td. |
| 12 | No-Ln variant. Only `cut + Lx_cut` was tested (the `+cut` arm of `cgd-eval.py:140`); no arm has `cut` alone. | `cgd-eval.py:140-141` | Spec uses the tested pair; a `cut`-only arm is acceptance step 2. |
| 13 | GD/BO (+4.4 [+2.7, +6.1], mostly H, R, partly fitted on them) beats the cutoff add-on as a gain; merged14 left them out of the score by decision. | `cutoff-vs-gdbo.md:88`; KNOWLEDGE 5ao | Not a contradiction of the cutoff result. The cutoff is justified by never-fitted V (+6.9 [+0.0, +12.9] over GD/BO) and by being single-frame; stated here so nobody reads +1.2 as the ceiling. |
| 14 | `prob-score-proto.md`: the EXIF mean term a = 0.014 log2 px; nothing on the cutoff. | `prob-score-proto.md:7` | No bearing on the cutoff. No EXIF gain. |

## 2. The reading spec (cut_i)

### 2.1 Input

Per frame, the black-subtracted RAW mosaic window and the CFA phase from the file. Green planes G1, G2: `rawfeat.plane_offsets(ph, origin)` entries 1 and 2 (their order and offsets come from the file); `d12 = ((r2 - r1)/2, (c2 - c1)/2)` in plane px (the R5 Mark II RGGB case gives (0.5, -0.5)). Crop both planes to the common shape. Unit: DN above the per-plane black level.

### 2.2 Window

- Square, side `Ls = min(480, 2 floor(min(w, h) / 2))` sensor px, centred in the target window (plane side `Ls/2`); 240 plane px at the cap (the tested crop).
- Minimum side: 160 sensor px (80 plane px) for ISO <= 6400, 240 for ISO >= 12800 (ISO from EXIF; research note section 6). Below it the reading is **missing**. ET's MIN_PLANE 32 plane px stays its own rule.
- ROI kind: **AF box or the Subject Fusion zone window only.** A mask ROI (Subject mask) gives **missing** in merged15: the Tukey-times-blurred-mask path of ET was never evaluated with the cutoff (edges of a mask leak into every bin; unmeasured).
- The window of all frames of a burst should match; if the sides within a burst differ by more than 25 %, record the side with the reading (`n_plane`) and report in the explain dict; acceptance step 4 tests the effect.

### 2.3 Estimator

1. `P = plane - plane_fit` (least-squares `a + b y + c x`, closed form allowed), for G1 and G2; multiply by `win = tukey(h, 0.25) x tukey(w, 0.25)` (`tukey` as in `cutoff-lib.py`: raised-cosine edges, `linspace(0, 1, n)`, edge share `alpha / 2` each).
2. `F1 = FFT2(P1 win)`, `F2 = FFT2(P2 win)`; `fy, fx` = FFT frequencies in cycles per plane px.
3. `X = F1 conj(F2) exp(+2 pi i (fy dy + fx dx))`.
4. Keep bins with `fx > 0` and `fy != 0` (half plane; axis lines out). `f = hypot(fy, fx) / 2` cycles per sensor px; keep `f <= 0.25`.
5. Bin `k = min(floor(f / 0.25 x 40), 39)`. Per bin: `S_k = sum Re X`, `V_k = sum Im^2 X`, `n_k = count`. `df = 0.00625`, `fc_k = (k + 0.5) df`.
6. `z_k = S_k / sqrt(max(V_k, 1e-30))`. The null (noise only) z has sd about 1.06-1.08: no noise line is needed. This is the **noise normalisation: none**; z is self-normalised by Im^2. The frame's noise line is not an input (so the reading survives a Frame Noise chain change, like `raw_td`).
7. First run from `K0 = 2`: `j = 2`, advance while `z_j >= 3`.
   - `j == 2` (bin 2 fails): `f_cut_i = fc_2 / 2 = 0.0078125`.
   - `j == 40` (all pass): `f_cut_i = 0.25`.
   - else `t = (z_{j-1} - 3) / max(z_{j-1} - z_j, 1e-12)`, `f_cut_i = fc_{j-1} + t df` (0 < t <= 1).
8. Output `x = log2(f_cut_i)`, cycles per sensor px; range [log2 0.0078125 = -7, log2 0.25 = -2].

Edge cases: a NaN z (all-zero bin) counts as failing; no bins have `n_k = 0` for windows >= 80 plane px.

### 2.4 Missing rules

Missing (stored as absent, centred as 0, **not** a J5 trigger): window under the minimum, mask ROI, decode failure, non-finite output. Not missing, but flagged for the explain dict: `pinned` (run reaches bin 40, below ISO 400 for discs under about 3.5 px: the reading carries no order information) and `floor` (bin 2 fails: below the footprint, high ISO or empty box). The tested arm treated both as valid readings; the refit does the same.

### 2.5 Storage

Store, per frame, `raw_cx` = the window side `Ls`, then `S_0..S_39` and `V_0..V_39` (single precision; about 650 bytes per frame as text, about 4.5 MB per 7000 frames). The rule (z = 3, K0, interpolation) is applied at score time, as `emptytarget.decide` is: a change of the rule then costs a model version, not a decode. This is a **design choice**, not a measured need.

### 2.6 Reuse of the Empty Target FFT

When the cutoff window equals the ET window (square, side <= 480 sensor px, no mask), the two FFT pairs and the phase-corrected X are shared; ET adds its three band masks, the cutoff its 40 radial bins; the extra cost is the binning (0.03-0.2 ms, derived, not timed with real FFT reuse). Otherwise run a second FFT pair (1.3 ms at 240 sensor px, 8.6 ms at 490; research note). Correctness must not depend on the sharing.

### 2.7 Reference function and test vectors

Reference: `cut_i_reading(g1, g2, d12)` in `notes/eagle/proto/2026-10-20-cutoff-spec-ref.py`. It is `cutoff-lib.py` (`tukey`, `detrend`, `cross_spectrum`, `radial`, `cutoff_run`) plus the `cut_interp` crossing of `cgd-eval.py`; the script asserts that its f_run equals `cutoff_lib.cutoff_run` on each vector. `--dump DIR` writes `g1`, `g2` (float64, row-major, 240 x 240 plane px) and `expected.json` for a C++ test.

Test vectors (synthetic scene alpha 2, 3 edges, 480 sensor px, floor f/5.6 on 4.39 um with sigma0 0.6, disc d sensor px, Poisson-Gaussian noise `var = a m + b` from the R5 Mark II line of KNOWLEDGE section 4, test assumption). Run checked numerically:

| vector | ISO | d (px) | f_run | **f_cut_i** | passing bins |
|---|---|---|---|---|---|
| V1 pinned | 100 | 0 | 0.24688 | **0.25000** | 38 |
| V2 interior | 1600 | 8 | 0.13437 | **0.13760** | 20 |
| V3 high ISO | 12800 | 8 | 0.10938 | **0.11209** | 16 |
| V4 noise only (240 plane px, 5 seed) | - | - | - | **0.0078125** | 0 |

C++ acceptance: on the dumped arrays, `f_cut_i` within 1e-4 relative of expected and the same `k` (bin counts must agree exactly). Window check (V2 data cropped to 240, 320 sensor px): 0.13360 and 0.13401 against 0.13760 at 480: the reading falls by 0.04 log2 at 240 px, 0.04 at 320 (a window-size bias of this order at ISO 1600, not tested at higher ISO).

Derived only: the Re/Im variance equality for a fixed scene; checked numerically: null z sd (1.063), the vectors, f_run equality with the lib.

## 3. The merged15 integration spec

### 3.1 Terms

PHI gains two terms, `cut` and `Lx_cut` (`Lx_cut = Ln x cut`), 14 in total, burst-centred like `les` (`phi_matrix` / `centre`): a frame without a reading takes 0 after centring; the burst median is over frames with a reading. `x = log2 f_cut_i` enters raw (no standardisation; `les` is raw as well) and the refit uses the same scaling as `cgd-eval.py`.

**With the Ln interaction.** Reasons: (a) the reading pins at Nyquist below ISO 400 and is noisy at ISO >= 12800, so its useful weight is a function of the noise level; `Lx_cut` is the only knob for that in the shipped structure; (b) it is the arm that was tested (`+cut`, `cgd-eval.py:140`), +1.2 [+0.0, +2.3]; (c) the same shape as `les`, `tdf`, `tdm`. The no-Ln arm was never run: acceptance step 2.

Stage B is **unchanged in structure**: no cut term (absolute use killed, 5ap), but `b_C` and the Stage-B constants are refitted because C changes, as merged14 did. User fusion weights: `GROUP['cut'] = 'detail'` (same spectrum as the Detail SNR), `INPUT_OF` extended, balance rows in the explain dict.

### 3.2 Window and ROI

As section 2.2. The Fusion Score of a mask Subject frame has no cutoff (missing); a frame with the cutoff missing keeps its merged14 behaviour exactly (0 after centring), so merged15 equals merged14 plus a refit on those frames.

### 3.3 Version bumps

| constant | now | merged15 |
|---|---|---|
| `merged.MODEL_V` | merged14n | merged15 |
| `rawgate.GATE_V` | g19 | g20 (a new stored field) |
| `af_field.CACHE_V` | c20 | c21 |
| cppmodel library tag | lib3g16f | next tag, if the cutoff is a library export (probe with `hasattr`, as for newer exports) |
| `STAGE_A`, `STAGE_B`, `K_SLOPE` | 12 terms | 14-term refit, same ridge, `1 / sqrt(pairs per burst)` row weights |

Docs: an ALGORITHMS row "Cross Cutoff" (proposed name), the Fusion Score row, FOCUS-MODEL, KNOWLEDGE.

### 3.4 Kill rule (5as, unchanged, plus two conditions)

Drop the terms when, on the grown V (leave one scene out, scene bootstrap, paired against merged14 refit on the same pairs, `analysis-scripts/pairval/validate.py`): (a) the CI of `+cut - merged14_ho` lies entirely below 0 in any set or ISO band; or (b) the overall held-out gain is under +0.5 point; or (c) the refit costs the pre-registered low-ISO RAW-path set (5au, tranche answers unread at the time of writing) a CI entirely below 0 at ISO < 1600, where the reading is pinned; or (d) the AF-box window test (step 4) moves the reading by more than 0.15 log2 median across box sizes of one burst.

### 3.5 Acceptance steps (in order; sets are human pair picks; V is never fitted)

1. Controls in the cgd harness: `+cut_m14` (the m14 definition) next to `+cut_i`, to settle contradiction 3. No decision from it alone.
2. `cut` only (no `Lx_cut`) against `cut + Lx_cut`.
3. `+cut_i` on H, C, P, R, V1, V2, by ISO band and static / moving; report with scene bootstrap; refit weights shown. Rule 3.4.
4. AF-box window: compute the reading on the production window (box size, aspect, centre crop to a square) for the frames of the pair crops' bursts and check (i) the within-burst Spearman against the crop reading, (ii) the ties, (iii) the median shift when the side varies. The pair crops cannot show this.
5. Pre-registered test on the low-ISO set (5au) when graded: gain paired against merged14_ho; no CI below 0.
6. Only then the refit constants are written to `merged.py` (not by this note).

### 3.6 Interaction with Detail SNR (tdf, tdm)

Same spectrum X, the same windowed FFT; the single-reading comparison is a tie (-1.0 [-3.3, +0.9]). The measured add-on shows the cutoff adds something over `tdf`, `tdm` (+1.2), so neither is demonstrably redundant yet. Guess (untested): `tdf` (0.08-0.25) overlaps the cutoff for sharp frames, `tdm` (0.03-0.08) for very blurred frames; `tdf` is the likelier candidate to drop. Rule: after step 3, run ablations (drop tdf, drop tdm, drop both) with the cutoff present; drop a Detail term only when the held-out change is inside +-0.3 point with a CI covering 0 for every set; otherwise keep both (they cost no extra decode). Removing one changes the user fusion weights meaning (`GROUP`), so it needs its own version bump.

## 4. Risk list

1. **Marginal evidence.** Lower CI bound +0.0; the gain sits on H (+2.3) and ISO >= 6400 (+2.0), while C static -0.5 and R static -1.2 are insignificant but negative. A +1 point change can disappear on new scenes.
2. **Window mismatch.** Pair crops are 480 px squares, production boxes vary. A smaller or different window reads blurrier at a fixed z, and the burst-centred term assumes equal windows. Untested.
3. **Pinned and floor states.** About 18-25 % of pairs tie (pinned at low ISO); the term then only acts through other frames of the burst. A burst entirely pinned gives zero weight and no harm; a mixed burst can be dominated by one unpinned frame.
4. **Motion and anisotropy.** The radial reading is an average; a line blur reads like a smaller disc in the average (research note section 7). The cutoff does not separate motion from defocus.
5. **Real defocus has a pedestal.** A 1-3 % power tail to Nyquist keeps z >= 3 at high SNR, so the reading has no disc zero; the disc scale 1.22 / f is a label, not a measurement. Do not show it in px.
6. **C-RAW and in-camera filtering.** Not checked on the files that feed merged15 beyond the research note section 8; a wavelet-quantised file changes the fine bins.
7. **Mask ROI.** Missing by design; a subject-mask-only workflow loses the term.
8. **Cache and stored field size.** New field `raw_cx`; changing the rule later is free, changing the window needs a decode.
9. **Single scene leakage.** H partly overlaps what Band Ladder and Green Detail were fitted on; the cutoff itself was never fitted on pairs before 5as, but the Stage A refit will see them.

## 5. What is derived, checked, cited

- Derived: the half-plane z, equal Re/Im variance, the interpolation range, the Ln-interaction rationale, the cost of reuse (0.03-0.2 ms from the research note's binning timing).
- Checked numerically (this run, synthetic): the reference function against `cutoff-lib` (f_run identical), the four test vectors, the window dependence at ISO 1600, null z sd 1.063.
- Cited: all table numbers (research note, cutoff-vs-gdbo, merged14-design, tabicl, prob-score) are from those notes; nothing on real frames was re-run.
- Guess: which Detail SNR band is redundant.
