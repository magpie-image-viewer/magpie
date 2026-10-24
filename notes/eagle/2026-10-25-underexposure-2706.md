# Underexposed target R52_2706 (owner debug package 4a361d): what is exposure-dependent

eagle, 2026-10-25.
- Inputs: the owner's debug package (frame R52_2706 of the bird-in-flight burst 2696-2742).
- Replay: `tools/debug_replay.py`, image-debug skill.
- Scripts: `<magpie-data>/eagle-underexp/` a_expo, b_rawbox, c_terms (outputs *.out; replay in `replay/`). The CR3 copies of the
  package were deleted; the frame is in `testsets/bif-bursts-2026-10-24`.
- Owner grade (human, plain-crop view): **sharp**. Main: very soft (u_hat 6.60, S 2.2, rank 44 of 47 in its burst). Everything
  else here is agent measurement.

## 1. Answer

The target is about 6.5 stops below a mid-grey placement. Two readings are not exposure-invariant and both feed the score:

1. **The embedded-JPEG box** (merged14n: below the noise switch, here an ISO 200 frame, fa_p / fa_tile75 / es_n50 come from the camera
   JPEG). The JPEG box has a median grey of 6 / 255 and only 21 distinct levels, so the box readings measure the JPEG's
   quantisation, not the image: no edge tile (No-Edge cap), es_n50 0.031 vs the RAW Box's 0.113.
   - **This is a bug.** A properly exposed copy of the same scene would read differently, and no gain can recover it: the 8-bit
     JPEG has lost the information.
2. **The Detail SNR terms tdf / tdm** in Stage A. They are gain-invariant (true SNRs), but they are SNR magnitudes used as blur
   evidence, and they are burst-centred. 2706's tdf / tdm are 1.1 log10 below its burst's median because its target is 6.5 stops
   darker than siblings whose AF box sat on bright sky (burst target level q10 / q50 / q90: 43 / 80 / 2609 DN).
   - Stage A turns that into -6.2 logit-units of "blur" (tdf -2.59, tdm -3.63).
   - This breaks the owner's rule "noise sets the ceiling and de-biases readings; no direct penalty".
   - The Band Ratio of the same two numbers (tdm - tdf) cancels exposure, contrast and noise: 2706 reads 1.17 vs 1.28 for the
     burst's owner-sharp frames, i.e. as sharp.

Exposure normalisation before measurement does not fix this, and is not needed where the code is right:
- The RAW Box already normalises: the Scoring Tone gain is x70 here, and `tone_m(y)` vs `tone_m(8 y)` differ by 0 grey levels,
  i.e. it is exposure-invariant (checked).
- No gain can add information beyond the RAW SNR.

**Fix targets:**
1. `field/rawgate.py:jpeg_box` (and its callers): use the JPEG box only when the JPEG box holds the RAW's tone range, else the RAW
   Box. Proposed test: JPEG box p99 - p1 >= 32 grey levels and median in [32, 223]; constants in 8-bit tone, not sensor units.
   Scoring 2706 on the RAW Box alone moves its u_hat from 6.60 to 4.43. That is not enough, because of item 2.
2. `field/merged.py` Stage A: replace the absolute Detail SNR terms (tdf, tdm, Lx_tdf, Lx_tdm) with exposure-invariant forms:
   - the Band Ratio tdm - tdf, gated on z_fine >= 3;
   - plus the noise only in the limit, through the target-level SNR. Here sn_ref 0.71 is a reference-exposure noise and does not
     see that the target is 6.5 stops under; the Resolvable Blur D_n (KB 5bl), from the frame's own cross spectrum, does.
   - This needs a refit and the pair table (validate.py H / C / P) before any merge.

## 2. Numbers

**Exposure** (`a_expo.out`; black 512, white 16383, 14 bit).

| measure | value |
|---|---|
| RAW box, all CFA, above black | p1 9 DN, p50 32 DN, p99 62 DN (0.2 % of full scale at the median) |
| stops below clipping (median) | 9.0 |
| stops below mid-grey placement | 6.5 |
| embedded JPEG box | p1 / p50 / p99 = 4 / 6 / 9 grey, max 46, 21 distinct levels |
| Scoring Tone gain | x70.1 (100 distinct grey levels after it) |

**Noise.**
- The frame's own noise line failed (no usable slope); the folder pool gives a 0.70, b 39.7 DN^2.
- At the median: shot variance a m = 22, read variance 40, so sigma is about 7.9 DN against a structure range p10-p90 of 30 DN.
- Low SNR, but the RAW still carries the detail the owner sees at +3 EV.

**Replay** (`replay/summary.md`). 4 mismatches, all explained:
- rb_sn_ref is missing in the package row (the noise line failed), so the runtime fell back to the ISO rule and the JPEG box.
- fa_p / fa_tile75: the replay reads the RAW Box, the runtime the JPEG box.
- The Fusion p differs because the runtime is burst-relative and the replay is one frame.
- Gates-off replay on the RAW Box: p 0.705, likely (capped by the No-Edge Rule).

**Which readings depend on what:**

| reading | depends on exposure? | why |
|---|---|---|
| JPEG box (fa_p, fa_tile75, es_n50 on box_src jpeg; lib_* rows, Library View) | **yes** | 8-bit camera tone; this frame has 21 levels |
| RAW Box rb_* (Scoring Tone) | no | per-window gain to median 0.18, checked bit-exact under x8 |
| es_n50 RAW | no | contrast-normalised |
| x_E / ew_s, raw_cut | no; SNR-limited only | G1 x G2 against the frame's own noise line, so gain-invariant; legitimately weaker at low SNR |
| tdf / tdm | no under gain; yes as blur evidence | SNR magnitudes, used burst-centred as blur |
| Band Ratio (tdm - tdf) | no | exposure, contrast and noise cancel |

**Term breakdown inside the burst** (RAW Box inputs, `c_terms.out`):
- u_hat 4.43, C -10.27.
- Terms: tdm -3.63, tdf -2.59, les -1.97 (RAW es 0.113 vs burst median), fa_tile75 +0.62 (missing: no tile), x_E -0.13.
- The two Detail SNR terms carry 60 % of the "blur".
